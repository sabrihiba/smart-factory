from typing import Literal, NotRequired, TypedDict

from shared.schemas import (
    AgentMessage,
    AnomalyAlert,
    Decision,
    Machine,
    ProductionOperation,
    ProductionOrder,
    ProductionSchedule,
    Proposal,
    ProposedAction,
    SensorReading,
)

WorkflowStage = Literal[
    "supervision", "coordinator", "planning", "resources", "validation"
]


class WorkflowIssue(TypedDict):
    stage: WorkflowStage
    error_type: str
    request_id: NotRequired[str]
    proposal_id: NotRequired[str]


class IndustrialState(TypedDict):
    # Initial industrial context
    sensor_reading: SensorReading
    machines: list[Machine]
    orders: list[ProductionOrder]
    operations: list[ProductionOperation]
    current_schedule: ProductionSchedule

    # Generated during execution
    correlation_id: NotRequired[str]
    message_history: NotRequired[list[AgentMessage]]
    alert: NotRequired[AnomalyAlert | None]
    decision: NotRequired[Decision | None]
    negotiation_id: NotRequired[str | None]
    consult_specialists: NotRequired[bool]
    proposals: NotRequired[list[Proposal]]
    valid_proposals: NotRequired[list[Proposal]]
    issues: NotRequired[list[WorkflowIssue]]
    negotiation_rounds: NotRequired[list[dict]]
    negotiation_outcome: NotRequired[str | None]
    negotiation_deadline: NotRequired[float | None]
    protective_actions: NotRequired[list[ProposedAction]]
    approval_request: NotRequired[dict | None]
    approval_audit: NotRequired[list[dict]]
