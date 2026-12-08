from datetime import datetime, timezone
from uuid import uuid4

from pydantic import BaseModel, Field

from shared.enums import (
    ActionType,
    AgentType,
    ProposalStatus,
)
from shared.schemas.production import ProductionSchedule


class NegotiationRequest(BaseModel):
    request_id: str = Field(default_factory=lambda: str(uuid4()))

    negotiation_id: str = Field(default_factory=lambda: str(uuid4()))

    alert_id: str

    machine_id: str

    sender: AgentType = AgentType.COORDINATOR

    recipient: AgentType

    objective: str = Field(min_length=1)

    constraints: list[str] = Field(default_factory=list)

    round_number: int = Field(default=1, ge=1)

    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ProposedAction(BaseModel):
    action_type: ActionType

    machine_id: str | None = None

    target_machine_id: str | None = None

    speed_factor: float | None = Field(default=None, ge=0, le=1)

    operation_ids: list[str] = Field(default_factory=list)


class Proposal(BaseModel):
    proposal_id: str = Field(default_factory=lambda: str(uuid4()))

    request_id: str

    negotiation_id: str

    agent: AgentType

    actions: list[ProposedAction] = Field(default_factory=list)

    proposed_schedule: ProductionSchedule | None = None

    explanation: str = Field(min_length=1)

    estimated_delay_minutes: float = Field(ge=0)

    feasible: bool

    constraints_violated: list[str] = Field(default_factory=list)

    status: ProposalStatus = ProposalStatus.PROPOSED

    round_number: int = Field(default=1, ge=1)

    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
