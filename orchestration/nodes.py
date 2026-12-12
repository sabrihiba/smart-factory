import asyncio
from collections.abc import Callable
from copy import deepcopy
from inspect import isawaitable, iscoroutinefunction
from typing import Any, Protocol
from uuid import uuid4

from agents.coordinator.async_compat import BlockingCallAdapter
from agents.coordinator.reactive_agent import ReactiveCoordinatorAgent
from orchestration.state import IndustrialState, WorkflowIssue
from shared.enums import AgentType, DecisionStatus, Severity
from shared.interfaces import (
    CoordinatorAgentInterface,
    PlanningAgentInterface,
    ResourceAgentInterface,
    SupervisionAgentInterface,
)
from shared.schemas import AnomalyAlert, Decision, NegotiationRequest, Proposal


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
    ):
        self.supervision_agent = supervision_agent
        self.coordinator_agent = coordinator_agent
        self.planning_agent = planning_agent
        self.resource_agent = resource_agent
        self.agent_timeout = agent_timeout
        self.coordinator_timeout = coordinator_timeout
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
        async with asyncio.timeout(timeout):
            args, kwargs = deepcopy((args, kwargs))
            if iscoroutinefunction(operation):
                return await operation(*args, **kwargs)
            if legacy:
                result = await asyncio.to_thread(operation, *args, **kwargs)
            else:
                result = await adapter.call(operation, *args, **kwargs)
            return await result if isawaitable(result) else result

    async def supervision_node(
        self, state: IndustrialState, *, legacy: bool = False
    ) -> dict:
        update = {
            "alert": None,
            "decision": None,
            "negotiation_id": None,
            "consult_specialists": False,
            "proposals": [],
            "valid_proposals": [],
            "issues": [],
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
            update["alert"] = alert
        except Exception as exc:
            update["issues"] = [
                {"stage": "supervision", "error_type": type(exc).__name__}
            ]
        return update

    async def coordinator_node(
        self, state: IndustrialState, *, legacy: bool = False
    ) -> dict:
        alert = state["alert"]
        if alert is None:
            return {}

        decision = self._reactive.handle_alert(alert)
        issues = state["issues"]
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
        return {
            "decision": decision,
            "negotiation_id": negotiation_id,
            "consult_specialists": consult,
            "issues": issues,
        }

    async def planning_node(
        self, state: IndustrialState, *, legacy: bool = False
    ) -> dict:
        return await self._propose(
            state,
            recipient=AgentType.PLANNING,
            operation=self.planning_agent.propose,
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
            operation=self.resource_agent.propose,
            adapter=self._resource_calls,
            objective="Find suitable alternative industrial resources.",
            legacy=legacy,
        )

    async def _propose(
        self,
        state: IndustrialState,
        *,
        recipient: AgentType,
        operation: Callable[..., Any],
        adapter: BlockingCallAdapter,
        objective: str,
        legacy: bool,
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
        )
        try:
            result = await self._call(
                operation,
                adapter,
                request=request,
                machines=state["machines"],
                operations=state["operations"],
                current_schedule=state["current_schedule"],
                timeout=self.agent_timeout,
                legacy=legacy,
                **kwargs,
            )
            proposal = Proposal.model_validate(result)
            if (
                proposal.negotiation_id != request.negotiation_id
                or proposal.request_id != request.request_id
                or proposal.agent != request.recipient
                or proposal.round_number != request.round_number
            ):
                raise ValueError("Proposal does not match its request.")
        except Exception as exc:
            issue: WorkflowIssue = {
                "stage": "planning" if recipient == AgentType.PLANNING else "resources",
                "error_type": type(exc).__name__,
                "request_id": request.request_id,
            }
            return {"issues": [*state["issues"], issue]}
        return {"proposals": [*state["proposals"], proposal]}

    async def validation_node(
        self, state: IndustrialState, *, legacy: bool = False
    ) -> dict:
        valid_proposals = []
        issues = list(state["issues"])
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
                    timeout=self.agent_timeout,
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

        return {"valid_proposals": valid_proposals, "issues": issues}
