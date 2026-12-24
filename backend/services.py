"""Services métier locaux indépendants des protocoles de communication."""

from datetime import datetime

from optimization.scheduler import create_schedule
from shared.schemas import (
    AnomalyAlert,
    Decision,
    Machine,
    NegotiationRequest,
    ProductionOperation,
    ProductionOrder,
    ProductionSchedule,
    Proposal,
)


class FactoryStore:
    """Magasin local en mémoire pour les API et tests de bout en bout."""

    def __init__(self):
        self._machines: dict[str, Machine] = {}
        self._orders: dict[str, ProductionOrder] = {}
        self._operations: dict[str, ProductionOperation] = {}
        self._schedules: list[ProductionSchedule] = []
        self._requests: dict[str, NegotiationRequest] = {}
        self._alerts: dict[str, AnomalyAlert] = {}
        self._proposals: dict[str, Proposal] = {}
        self._decisions: dict[str, Decision] = {}
        self._current_schedule: ProductionSchedule | None = None

    def add_machine(self, machine: Machine) -> Machine:
        self._machines[machine.machine_id] = machine
        return machine

    def list_machines(self) -> list[Machine]:
        return list(self._machines.values())

    def add_order(self, order: ProductionOrder) -> ProductionOrder:
        self._orders[order.order_id] = order
        return order

    def list_orders(self) -> list[ProductionOrder]:
        return list(self._orders.values())

    def add_operation(
        self,
        operation: ProductionOperation,
    ) -> ProductionOperation:
        self._operations[operation.operation_id] = operation
        return operation

    def list_operations(self) -> list[ProductionOperation]:
        return list(self._operations.values())

    def optimize(self, start_time: str) -> ProductionSchedule:
        start = datetime.fromisoformat(start_time)
        schedule = create_schedule(
            orders=self.list_orders(),
            operations=self.list_operations(),
            machines=self.list_machines(),
            start_time=start,
        )
        self.set_current_schedule(schedule)
        return schedule

    def list_schedules(self) -> list[ProductionSchedule]:
        return list(self._schedules)

    def set_current_schedule(self, schedule: ProductionSchedule) -> None:
        self._current_schedule = schedule
        self._schedules.append(schedule)

    def require_current_schedule(self) -> ProductionSchedule:
        if self._current_schedule is None:
            raise ValueError("Aucun planning courant disponible.")
        return self._current_schedule

    def add_negotiation_request(
        self,
        request: NegotiationRequest,
    ) -> NegotiationRequest:
        self._requests[request.request_id] = request
        return request

    def add_alert(self, alert: AnomalyAlert) -> AnomalyAlert:
        self._alerts[alert.alert_id] = alert
        return alert

    def list_alerts(self) -> list[AnomalyAlert]:
        return list(self._alerts.values())

    def add_proposal(self, proposal: Proposal) -> Proposal:
        self._proposals[proposal.proposal_id] = proposal
        return proposal

    def list_proposals(self) -> list[Proposal]:
        return list(self._proposals.values())

    def add_decision(self, decision: Decision) -> Decision:
        self._decisions[decision.decision_id] = decision
        return decision

    def list_decisions(self) -> list[Decision]:
        return list(self._decisions.values())
