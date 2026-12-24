import asyncio
from collections.abc import Callable
from copy import deepcopy
from inspect import isawaitable, iscoroutinefunction
from time import time
from typing import Any, Protocol
from uuid import uuid4

from langgraph.types import interrupt

from agents.coordinator.async_compat import BlockingCallAdapter
from agents.coordinator.reactive_agent import ReactiveCoordinatorAgent
from communication.payloads import ErrorPayload, ProposalDisposition
from communication.service import CommunicationService
from negotiation.arbitration import NegotiationPolicy, allocation, rank_proposals
from orchestration.approval import ApprovalPolicy, ApprovalRequest, authorized_candidate
from orchestration.state import IndustrialState, WorkflowIssue
from shared.enums import ActionType, AgentType, DecisionStatus, MessageType, Severity
from shared.interfaces import (
    CoordinatorAgentInterface,
    PlanningAgentInterface,
    ResourceAgentInterface,
    SupervisionAgentInterface,
)
from shared.schemas import (
    AgentMessage,
    AnomalyAlert,
    Decision,
    NegotiationRequest,
    ProposedAction,
)


class AsyncCoordinator(Protocol):
    async def ahandle_alert(self, alert: AnomalyAlert) -> Decision: ...


class IndustrialNodes:
    def __init__(
        self,
        supervision_agent: SupervisionAgentInterface,
        coordinator_agent: CoordinatorAgentInterface | AsyncCoordinator,
        planning_agent: PlanningAgentInterface,
        resource_agent: ResourceAgentInterface,
        *,
        agent_timeout: float,
        coordinator_timeout: float,
        communication_service: CommunicationService | None = None,
        negotiation_policy: NegotiationPolicy | None = None,
        approval_policy: ApprovalPolicy | None = None,
    ):
        self.supervision_agent = supervision_agent
        self.coordinator_agent = coordinator_agent
        self.planning_agent = planning_agent
        self.resource_agent = resource_agent
        self.agent_timeout = agent_timeout
        self.coordinator_timeout = coordinator_timeout
        self._negotiation_policy = negotiation_policy
        self._approval_policy = approval_policy
        self._communication = (
            communication_service
            if communication_service is not None
            else CommunicationService()
        )
        self._reactive = ReactiveCoordinatorAgent()
        self._supervision_calls = BlockingCallAdapter()
        self._coordinator_calls = BlockingCallAdapter()
        self._planning_calls = BlockingCallAdapter()
        self._resource_calls = BlockingCallAdapter()

    async def _call(
        self,
        operation: Callable[..., Any],
        adapter: BlockingCallAdapter,
        *args: Any,
        timeout: float,
        legacy: bool,
        **kwargs: Any,
    ) -> Any:
        if timeout <= 0:
            raise TimeoutError
        async with asyncio.timeout(timeout):
            args, kwargs = deepcopy((args, kwargs))
            if iscoroutinefunction(operation):
                return await operation(*args, **kwargs)
            if legacy:
                result = await asyncio.to_thread(operation, *args, **kwargs)
            else:
                result = await adapter.call(operation, *args, **kwargs)
            return await result if isawaitable(result) else result

    def _record_error(
        self,
        history: list[AgentMessage],
        correlation_id: str,
        sender: AgentType,
        recipient: AgentType,
        error: ErrorPayload,
    ) -> list[AgentMessage]:
        message = self._communication.factory.create(
            MessageType.ERROR,
            error,
            sender=sender,
            recipient=recipient,
            correlation_id=correlation_id,
        )
        return self._communication.record(history, message)

    async def supervision_node(
        self, state: IndustrialState, *, legacy: bool = False
    ) -> dict:
        correlation_id = str(uuid4())
        update = {
            "correlation_id": correlation_id,
            "message_history": [],
            "alert": None,
            "decision": None,
            "negotiation_id": None,
            "consult_specialists": False,
            "proposals": [],
            "valid_proposals": [],
            "issues": [],
            "negotiation_rounds": [],
            "negotiation_outcome": None,
            "negotiation_deadline": None,
            "protective_actions": [],
            "approval_request": None,
            "approval_audit": [],
        }
        reading = state["sensor_reading"]
        try:
            result = await self._call(
                self.supervision_agent.analyze,
                self._supervision_calls,
                reading,
                timeout=self.agent_timeout,
                legacy=legacy,
            )
            alert = AnomalyAlert.model_validate(result)
            if reading.machine_id != alert.machine_id or (
                alert.sensor_reading.machine_id != reading.machine_id
            ):
                raise ValueError(
                    "Supervision alert does not match the reading's machine."
                )
            message = self._communication.factory.create(
                MessageType.ALERT,
                alert,
                sender=AgentType.SUPERVISION,
                recipient=AgentType.COORDINATOR,
                correlation_id=correlation_id,
            )
            update["message_history"] = self._communication.record([], message)
            update["alert"] = alert
            if alert.severity == Severity.CRITICAL and any(
                machine.machine_id == alert.machine_id for machine in state["machines"]
            ):
                update["protective_actions"] = [
                    ProposedAction(
                        action_type=ActionType.STOP_MACHINE, machine_id=alert.machine_id
                    )
                ]
        except Exception as exc:
            update["issues"] = [
                {"stage": "supervision", "error_type": type(exc).__name__}
            ]
            update["message_history"] = self._record_error(
                [],
                correlation_id,
                AgentType.SUPERVISION,
                AgentType.COORDINATOR,
                ErrorPayload.from_exception(exc),
            )
        return update

    async def coordinator_node(
        self, state: IndustrialState, *, legacy: bool = False
    ) -> dict:
        alert = state["alert"]
        if alert is None:
            return {}

        decision = self._reactive.handle_alert(alert)
        issues = state["issues"]
        history = state["message_history"]
        alert_message = history[0]
        if (
            alert.severity != Severity.NORMAL
            and type(self.coordinator_agent) is not ReactiveCoordinatorAgent
        ):
            try:
                native = getattr(self.coordinator_agent, "ahandle_alert", None)
                synchronous = getattr(self.coordinator_agent, "handle_alert", None)
                use_native = iscoroutinefunction(native) and (
                    not legacy or not callable(synchronous)
                )
                operation = native if use_native else synchronous
                if not callable(operation):
                    raise TypeError("Coordinator has no supported alert handler.")
                result = await self._call(
                    operation,
                    self._coordinator_calls,
                    alert,
                    timeout=self.coordinator_timeout,
                    legacy=legacy,
                )
                candidate = Decision.model_validate(result)
                if (
                    candidate.alert_id != alert.alert_id
                    or not candidate.decision_id.strip()
                    or candidate.status != DecisionStatus.PENDING
                    or candidate.actions != decision.actions
                    or candidate.requires_human_approval
                    != decision.requires_human_approval
                ):
                    raise ValueError(
                        "Coordinator decision violates the initial policy."
                    )
                decision = candidate
            except Exception as exc:
                decision.explanation += " Reactive fallback applied by LangGraph."
                issues = [
                    *issues,
                    {"stage": "coordinator", "error_type": type(exc).__name__},
                ]
                history = self._record_error(
                    history,
                    state["correlation_id"],
                    AgentType.COORDINATOR,
                    AgentType.SUPERVISION,
                    ErrorPayload.from_exception(exc),
                )

        consult = alert.severity == Severity.CRITICAL or (
            alert.severity == Severity.WARNING
            and any(
                assignment.machine_id == alert.machine_id
                for assignment in state["current_schedule"].assignments
            )
        )
        negotiation_id = str(uuid4())
        if consult:
            decision = decision.model_copy(update={"negotiation_id": negotiation_id})
        policy = self._negotiation_policy
        decision_message = self._communication.factory.reply(
            alert_message, MessageType.DECISION, decision
        )
        return {
            "decision": decision,
            "negotiation_id": negotiation_id,
            "consult_specialists": consult,
            "negotiation_deadline": time() + policy.timeout
            if consult and policy
            else None,
            "issues": issues,
            "message_history": self._communication.record(history, decision_message),
        }

    async def planning_node(
        self, state: IndustrialState, *, legacy: bool = False
    ) -> dict:
        return await self._propose(
            state,
            recipient=AgentType.PLANNING,
            agent=self.planning_agent,
            adapter=self._planning_calls,
            objective="Propose a production adaptation after the detected anomaly.",
            legacy=legacy,
            orders=state["orders"],
        )

    async def resources_node(
        self, state: IndustrialState, *, legacy: bool = False
    ) -> dict:
        return await self._propose(
            state,
            recipient=AgentType.RESOURCES,
            agent=self.resource_agent,
            adapter=self._resource_calls,
            objective="Find suitable alternative industrial resources.",
            legacy=legacy,
        )

    async def _propose(
        self,
        state: IndustrialState,
        *,
        recipient: AgentType,
        agent: PlanningAgentInterface | ResourceAgentInterface,
        adapter: BlockingCallAdapter,
        objective: str,
        legacy: bool,
        round_number: int = 1,
        constraints: list[str] | None = None,
        **kwargs: Any,
    ) -> dict:
        if not state["consult_specialists"]:
            return {}

        alert, negotiation_id = state["alert"], state["negotiation_id"]
        assert alert is not None and negotiation_id is not None
        request = NegotiationRequest(
            negotiation_id=negotiation_id,
            alert_id=alert.alert_id,
            machine_id=alert.machine_id,
            recipient=recipient,
            objective=objective,
            round_number=round_number,
            constraints=constraints or [],
        )
        request_message = self._communication.factory.create(
            MessageType.REQUEST,
            request,
            sender=request.sender,
            recipient=request.recipient,
            correlation_id=state["correlation_id"],
        )

        async def deliver(payload: NegotiationRequest) -> Any:
            remote = getattr(type(agent), "propose_message", None)
            operation = agent.propose_message if remote is not None else agent.propose
            request_input = (
                {"message": request_message}
                if remote is not None
                else {"request": payload}
            )
            return await self._call(
                operation,
                adapter,
                machines=state["machines"],
                operations=state["operations"],
                current_schedule=state["current_schedule"],
                timeout=self._remaining_agent_time(state),
                legacy=legacy,
                **request_input,
                **kwargs,
            )

        exchange = await self._communication.exchange(
            state["message_history"], request_message, deliver
        )
        if exchange.error is not None:
            issue: WorkflowIssue = {
                "stage": "planning" if recipient == AgentType.PLANNING else "resources",
                "error_type": exchange.error.error_type,
                "request_id": request.request_id,
            }
            return {
                "issues": [*state["issues"], issue],
                "message_history": exchange.message_history,
            }
        assert exchange.proposal is not None
        return {
            "proposals": [*state["proposals"], exchange.proposal],
            "message_history": exchange.message_history,
        }

    async def validation_node(
        self, state: IndustrialState, *, legacy: bool = False
    ) -> dict:
        valid_proposals = []
        issues = list(state["issues"])
        history = state["message_history"]
        for proposal in state["proposals"]:
            if (
                not proposal.feasible
                or proposal.negotiation_id != state["negotiation_id"]
            ):
                continue

            try:
                accepted = await self._call(
                    self.resource_agent.validate_proposal,
                    self._resource_calls,
                    proposal=proposal,
                    machines=state["machines"],
                    operations=state["operations"],
                    current_schedule=state["current_schedule"],
                    timeout=self._remaining_agent_time(state),
                    legacy=legacy,
                )
                if not isinstance(accepted, bool):
                    raise TypeError("Proposal validation must return a boolean.")
                if accepted:
                    valid_proposals.append(proposal)
            except Exception as exc:
                issues.append(
                    {
                        "stage": "validation",
                        "error_type": type(exc).__name__,
                        "request_id": proposal.request_id,
                        "proposal_id": proposal.proposal_id,
                    }
                )
                history = self._record_error(
                    history,
                    state["correlation_id"],
                    AgentType.RESOURCES,
                    AgentType.COORDINATOR,
                    ErrorPayload.from_exception(
                        exc,
                        request_id=proposal.request_id,
                        negotiation_id=proposal.negotiation_id,
                        round_number=proposal.round_number,
                        proposal_id=proposal.proposal_id,
                    ),
                )

        return {
            "valid_proposals": valid_proposals,
            "issues": issues,
            "message_history": history,
        }

    def _remaining_agent_time(self, state: IndustrialState) -> float:
        deadline = state.get("negotiation_deadline")
        return (
            self.agent_timeout
            if deadline is None
            else min(self.agent_timeout, deadline - time())
        )

    async def arbitration_node(
        self, state: IndustrialState, *, legacy: bool = False
    ) -> dict:
        policy = self._negotiation_policy
        if policy is None or not state["consult_specialists"]:
            return {}
        decision = state["decision"]
        assert decision is not None
        current = dict(state)
        rounds = []
        ranked = []
        outcome = "no_feasible_proposal"
        try:
            deadline = state.get("negotiation_deadline")
            remaining = policy.timeout if deadline is None else deadline - time()
            if remaining <= 0:
                raise TimeoutError
            async with asyncio.timeout(remaining):
                for number in range(1, policy.max_rounds + 1):
                    eligible = rank_proposals(
                        current, current["valid_proposals"], policy
                    )
                    latest = [
                        proposal
                        for proposal in eligible
                        if proposal.round_number == number
                    ]
                    if latest:
                        ranked = latest
                    alternatives = {allocation(item) for item in latest}
                    conflict = len(alternatives) > 1
                    rounds.append(
                        {
                            "round_number": number,
                            "eligible_proposal_ids": [
                                item.proposal_id for item in latest
                            ],
                            "conflict": conflict,
                        }
                    )
                    if latest and not conflict or number == policy.max_rounds:
                        break
                    constraints = [
                        "Address competing allocations using the current context."
                        if conflict
                        else "Return a feasible alternative if one is available."
                    ]
                    for agent, role, adapter, extra in (
                        (
                            self.planning_agent,
                            AgentType.PLANNING,
                            self._planning_calls,
                            {"orders": current["orders"]},
                        ),
                        (
                            self.resource_agent,
                            AgentType.RESOURCES,
                            self._resource_calls,
                            {},
                        ),
                    ):
                        current.update(
                            await self._propose(
                                current,
                                agent=agent,
                                recipient=role,
                                adapter=adapter,
                                objective="Submit a counter-proposal.",
                                round_number=number + 1,
                                constraints=constraints,
                                legacy=legacy,
                                **extra,
                            )
                        )
                    previous = [
                        p
                        for p in current["valid_proposals"]
                        if p.round_number <= number
                    ]
                    new_round = dict(current)
                    new_round["proposals"] = [
                        p for p in current["proposals"] if p.round_number == number + 1
                    ]
                    current.update(await self.validation_node(new_round, legacy=legacy))
                    current["valid_proposals"] = previous + current["valid_proposals"]
        except TimeoutError:
            ranked = []
            outcome = "timed_out"
        history = current["message_history"]
        winner = ranked[0] if ranked else None
        if winner is not None:
            outcome = "selected"
            decision = decision.model_copy(
                update={
                    "selected_proposal_id": winner.proposal_id,
                    "actions": [*decision.actions, *winner.actions],
                    "estimated_delay_minutes": winner.estimated_delay_minutes,
                    "requires_human_approval": True,
                    "explanation": decision.explanation
                    + " Deterministic arbitration selected a candidate.",
                }
            )
        else:
            decision = decision.model_copy(
                update={
                    "requires_human_approval": True,
                    "explanation": decision.explanation
                    + " No alternative selected; human review required.",
                }
            )
        for message in tuple(history):
            if message.message_type not in {
                MessageType.PROPOSAL,
                MessageType.COUNTER_PROPOSAL,
            }:
                continue
            selected = bool(
                winner and winner.proposal_id == message.payload["proposal_id"]
            )
            disposition = ProposalDisposition.model_validate(
                {
                    key: message.payload[key]
                    for key in (
                        "proposal_id",
                        "request_id",
                        "negotiation_id",
                        "round_number",
                    )
                }
            )
            entry = self._communication.factory.reply(
                message,
                MessageType.ACCEPT if selected else MessageType.REJECT,
                disposition,
            )
            history = self._communication.record(history, entry)
        return {
            "decision": decision,
            "message_history": history,
            "proposals": current["proposals"],
            "valid_proposals": current["valid_proposals"],
            "issues": current["issues"],
            "negotiation_rounds": rounds,
            "negotiation_outcome": outcome,
        }

    async def prepare_approval_node(
        self, state: IndustrialState, *, legacy: bool = False
    ) -> dict:
        policy = self._approval_policy
        decision = state["decision"]
        if policy is None or decision is None:
            return {}
        try:
            authorized_candidate(state)
        except ValueError:
            return {
                "decision": decision.model_copy(
                    update={
                        "status": DecisionStatus.REJECTED,
                        "actions": state["protective_actions"]
                        or [
                            ProposedAction(
                                action_type=ActionType.REQUEST_HUMAN_APPROVAL
                            )
                        ],
                        "selected_proposal_id": None,
                        "approved_by": None,
                        "requires_human_approval": True,
                        "explanation": "Action guardrails rejected this decision.",
                    }
                )
            }
        if not decision.requires_human_approval:
            return {}
        return {"approval_request": policy.request(decision).model_dump(mode="json")}

    async def human_approval_node(
        self, state: IndustrialState, *, legacy: bool = False
    ) -> dict:
        policy = self._approval_policy
        decision = state["decision"]
        raw_request = state["approval_request"]
        if policy is None or decision is None or raw_request is None:
            return {}
        request = ApprovalRequest.model_validate(raw_request)
        outcome = "expired"
        approver = None
        context_revision = None
        while policy.now() < request.expires_at:
            response = interrupt(raw_request)
            if policy.now() >= request.expires_at:
                break
            try:
                proof = policy.verify(request, response)
            except (ValueError, PermissionError):
                continue
            approver = proof.approver
            outcome = "rejected"
            if proof.approved:
                try:
                    candidate = authorized_candidate(state)
                    if candidate is not None:
                        async with asyncio.timeout(self.agent_timeout):
                            current, context_revision = await policy.live_context(state)
                            if not rank_proposals(
                                current, [candidate], NegotiationPolicy()
                            ):
                                raise ValueError("Candidate is no longer feasible.")
                            eligible = await self._call(
                                self.resource_agent.validate_proposal,
                                self._resource_calls,
                                proposal=candidate,
                                machines=current["machines"],
                                operations=current["operations"],
                                current_schedule=current["current_schedule"],
                                timeout=self.agent_timeout,
                                legacy=legacy,
                            )
                            if eligible is not True:
                                raise ValueError(
                                    "Resources no longer validate the candidate."
                                )
                except Exception:
                    outcome = "failed_revalidation"
                else:
                    outcome = (
                        "approved" if policy.now() < request.expires_at else "expired"
                    )
            break
        approved = outcome == "approved"
        audit = {
            "request_id": request.request_id,
            "decision_id": decision.decision_id,
            "approver": approver,
            "outcome": outcome,
            "timestamp": policy.now().isoformat(),
            "expires_at": request.expires_at.isoformat(),
            "context_revision": context_revision,
        }
        return {
            "decision": decision.model_copy(
                update={
                    "status": DecisionStatus.APPROVED
                    if approved
                    else DecisionStatus.REJECTED,
                    "approved_by": approver if approved else None,
                }
            ),
            "approval_request": None,
            "approval_audit": [*state["approval_audit"], audit],
        }
