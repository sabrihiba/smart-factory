from typing import Protocol

from shared.schemas import (
    AnomalyAlert,
    Decision,
    Machine,
    NegotiationRequest,
    ProductionOperation,
    ProductionOrder,
    ProductionSchedule,
    Proposal,
    SensorReading,
)


class SupervisionAgentInterface(Protocol):
    def analyze(
        self,
        reading: SensorReading,
    ) -> AnomalyAlert: ...


class PlanningAgentInterface(Protocol):
    def propose(
        self,
        request: NegotiationRequest,
        orders: list[ProductionOrder],
        operations: list[ProductionOperation],
        machines: list[Machine],
        current_schedule: ProductionSchedule,
    ) -> Proposal: ...


class ResourceAgentInterface(Protocol):
    def propose(
        self,
        request: NegotiationRequest,
        machines: list[Machine],
        operations: list[ProductionOperation],
        current_schedule: ProductionSchedule,
    ) -> Proposal: ...

    def validate_proposal(
        self,
        proposal: Proposal,
        machines: list[Machine],
        operations: list[ProductionOperation],
        current_schedule: ProductionSchedule,
    ) -> bool: ...


class CoordinatorAgentInterface(Protocol):
    def handle_alert(
        self,
        alert: AnomalyAlert,
    ) -> Decision: ...
