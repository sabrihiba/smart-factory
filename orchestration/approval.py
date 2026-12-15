import asyncio
import hashlib
import hmac
import json
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from math import isfinite
from pathlib import Path
from uuid import uuid4

import aiosqlite
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool

from agents.coordinator.industrial_context import IndustrialContextProvider
from agents.coordinator.reactive_agent import ReactiveCoordinatorAgent
from negotiation.arbitration import NegotiationPolicy, rank_proposals
from orchestration.persistence import WorkflowConflict, WorkflowRunner
from orchestration.state import IndustrialState
from shared.enums import DecisionStatus
from shared.schemas import Decision, Proposal


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str
    decision_id: str
    issued_at: AwareDatetime
    expires_at: AwareDatetime


class ApprovalProof(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str
    decision_id: str
    approver: str
    approved: StrictBool
    issued_at: AwareDatetime
    signature: str = Field(pattern=r"^[0-9a-f]{64}$")


class ApprovalPolicy:
    def __init__(
        self,
        secret: bytes,
        allowed_approvers: set[str],
        *,
        provider: IndustrialContextProvider | None = None,
        ttl_seconds: float = 300,
        now: Callable[[], datetime] = utc_now,
    ):
        if (
            len(secret) < 32
            or not allowed_approvers
            or not isfinite(ttl_seconds)
            or ttl_seconds <= 0
        ):
            raise ValueError(
                "Approval requires a strong secret, authorized identities, and a TTL."
            )
        self._secret = secret
        self.allowed_approvers = frozenset(allowed_approvers)
        self.provider = provider
        self.ttl_seconds = ttl_seconds
        self.now = now

    def request(self, decision: Decision) -> ApprovalRequest:
        issued = self.now()
        return ApprovalRequest(
            request_id=str(uuid4()),
            decision_id=decision.decision_id,
            issued_at=issued,
            expires_at=issued + timedelta(seconds=self.ttl_seconds),
        )

    def _signature(self, proof: ApprovalProof) -> str:
        body = json.dumps(
            proof.model_dump(mode="json", exclude={"signature"}), sort_keys=True
        )
        return hmac.new(self._secret, body.encode(), hashlib.sha256).hexdigest()

    def attest(
        self, request: ApprovalRequest, *, authenticated_actor: str, approve: bool
    ) -> dict:
        """Trusted server boundary. Accept only an already authenticated principal."""
        if authenticated_actor not in self.allowed_approvers:
            raise PermissionError("Actor cannot approve or reject decisions.")
        proof = ApprovalProof(
            request_id=request.request_id,
            decision_id=request.decision_id,
            approver=authenticated_actor,
            approved=approve,
            issued_at=self.now(),
            signature="0" * 64,
        )
        return proof.model_copy(
            update={"signature": self._signature(proof)}
        ).model_dump(mode="json")

    def verify(self, request: ApprovalRequest, response: dict) -> ApprovalProof:
        proof = ApprovalProof.model_validate(response)
        if (
            proof.request_id != request.request_id
            or proof.decision_id != request.decision_id
            or proof.approver not in self.allowed_approvers
            or not request.issued_at
            <= proof.issued_at
            <= self.now()
            < request.expires_at
            or not hmac.compare_digest(proof.signature, self._signature(proof))
        ):
            raise PermissionError("Invalid approval proof.")
        return proof

    async def live_context(self, state: IndustrialState) -> tuple[IndustrialState, str]:
        if self.provider is None:
            raise ValueError(
                "An authoritative context provider is required for optimization."
            )
        snapshot = await asyncio.to_thread(self.provider.snapshot)
        snapshot.stamp.require_fresh(300)
        current = dict(state)
        current.update(
            {
                "machines": snapshot.machines,
                "orders": snapshot.orders,
                "operations": snapshot.operations,
                "current_schedule": snapshot.current_schedule,
            }
        )
        return current, snapshot.stamp.revision


def authorized_candidate(state: IndustrialState) -> Proposal | None:
    alert, decision = state["alert"], state["decision"]
    if alert is None or decision is None or decision.alert_id != alert.alert_id:
        raise ValueError("Decision has no corresponding alert.")
    if decision.status != DecisionStatus.PENDING or decision.approved_by is not None:
        raise ValueError("Only a pending decision enters approval.")
    if not any(machine.machine_id == alert.machine_id for machine in state["machines"]):
        raise ValueError("Alert machine is outside the current workflow.")
    baseline = ReactiveCoordinatorAgent().handle_alert(alert)
    candidate = None
    if decision.selected_proposal_id is not None:
        candidate = next(
            (
                item
                for item in state["valid_proposals"]
                if item.proposal_id == decision.selected_proposal_id
            ),
            None,
        )
        if candidate is None or not rank_proposals(
            state, [candidate], NegotiationPolicy()
        ):
            raise ValueError("Selected proposal failed deterministic checks.")
    expected = baseline.actions + (candidate.actions if candidate else [])
    if decision.actions != expected or (
        (baseline.requires_human_approval or candidate is not None)
        and not decision.requires_human_approval
    ):
        raise ValueError("Decision conflicts with the deterministic action policy.")
    return candidate


class ExecutionGate:
    """Atomically reserve an approved decision for the simulated execution boundary."""

    def __init__(
        self, database: str | Path, runner: WorkflowRunner, policy: ApprovalPolicy
    ):
        self.database = database
        self.runner = runner
        self.policy = policy

    async def claim(self, thread_id: str) -> Decision:
        snapshot = await self.runner.snapshot(thread_id)
        decision = snapshot.values.get("decision")
        audit = snapshot.values.get("approval_audit", [])
        if (
            snapshot.next
            or decision is None
            or decision.status != DecisionStatus.APPROVED
            or not audit
            or audit[-1]["outcome"] != "approved"
            or audit[-1]["decision_id"] != decision.decision_id
            or decision.approved_by not in self.policy.allowed_approvers
            or self.policy.now() >= datetime.fromisoformat(audit[-1]["expires_at"])
        ):
            raise WorkflowConflict("No unexpired approved decision is ready.")
        if decision.selected_proposal_id is not None:
            async with asyncio.timeout(10):
                _, revision = await self.policy.live_context(snapshot.values)
            if revision != audit[-1]["context_revision"]:
                raise WorkflowConflict("Industrial context changed after approval.")

        async with aiosqlite.connect(str(self.database)) as connection:
            await connection.execute(
                "CREATE TABLE IF NOT EXISTS execution_claims "
                "(decision_id TEXT PRIMARY KEY)"
            )
            async with connection.execute(
                "INSERT OR IGNORE INTO execution_claims (decision_id) VALUES (?)",
                (decision.decision_id,),
            ) as cursor:
                if cursor.rowcount != 1:
                    raise WorkflowConflict("Decision already claimed.")
            if self.policy.now() >= datetime.fromisoformat(audit[-1]["expires_at"]):
                raise WorkflowConflict("Approval expired before reservation.")
            await connection.commit()
        return decision
