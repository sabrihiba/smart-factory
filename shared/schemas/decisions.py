from datetime import datetime, timezone
from uuid import uuid4

from pydantic import BaseModel, Field, model_validator

from shared.enums import DecisionStatus
from shared.schemas.negotiation import ProposedAction


class Decision(BaseModel):
    decision_id: str = Field(default_factory=lambda: str(uuid4()))

    negotiation_id: str | None = None

    alert_id: str

    selected_proposal_id: str | None = None

    actions: list[ProposedAction] = Field(min_length=1)

    explanation: str = Field(min_length=1)

    estimated_delay_minutes: float = Field(default=0, ge=0)

    requires_human_approval: bool = True

    approved_by: str | None = None

    status: DecisionStatus = DecisionStatus.PENDING

    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="after")
    def validate_approval(self):
        protected_statuses = {
            DecisionStatus.APPROVED,
            DecisionStatus.EXECUTED,
        }

        if (
            self.requires_human_approval
            and self.status in protected_statuses
            and not self.approved_by
        ):
            raise ValueError("Human approval is required.")

        return self
