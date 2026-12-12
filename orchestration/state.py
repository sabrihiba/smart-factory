from typing import NotRequired, TypedDict

from shared.schemas import (
    AnomalyAlert,
    Decision,
    Machine,
    ProductionOperation,
    ProductionOrder,
    ProductionSchedule,
    Proposal,
    SensorReading,
)


class IndustrialState(TypedDict):
    # Initial industrial context
    sensor_reading: SensorReading

    machines: list[Machine]

    orders: list[ProductionOrder]

    operations: list[ProductionOperation]

    current_schedule: ProductionSchedule

    # Generated during execution
    alert: NotRequired[AnomalyAlert]

    decision: NotRequired[Decision]

    negotiation_id: NotRequired[str]

    proposals: NotRequired[list[Proposal]]

    valid_proposals: NotRequired[list[Proposal]]
