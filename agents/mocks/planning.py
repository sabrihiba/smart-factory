from shared.enums import (
    ActionType,
    AgentType,
    MachineStatus,
    Severity,
)
from shared.schemas import (
    Machine,
    NegotiationRequest,
    ProductionOperation,
    ProductionOrder,
    ProductionSchedule,
    Proposal,
    ProposedAction,
)


class MockPlanningAgent:
    def __init__(self):
        self.name = "Mock Planning Agent"

    def propose(
        self,
        request: NegotiationRequest,
        orders: list[ProductionOrder],
        operations: list[ProductionOperation],
        machines: list[Machine],
        current_schedule: ProductionSchedule,
    ) -> Proposal:

        affected_ids = {
            assignment.operation_id
            for assignment in current_schedule.assignments
            if assignment.machine_id == request.machine_id
        }

        affected_operations = [
            operation
            for operation in operations
            if operation.operation_id in affected_ids
        ]

        if not affected_operations:
            return self._infeasible(
                request,
                "No affected operations found.",
            )

        actions = []

        for operation in affected_operations:
            candidates = [
                machine
                for machine in machines
                if machine.machine_id != request.machine_id
                and machine.status == MachineStatus.AVAILABLE
                and machine.severity == Severity.NORMAL
                and machine.machine_id in operation.compatible_machine_ids
                and operation.operation_type in machine.compatible_operations
            ]

            if not candidates:
                return self._infeasible(
                    request,
                    "No compatible alternative machine found.",
                )

            target = candidates[0]

            actions.append(
                ProposedAction(
                    action_type=ActionType.REALLOCATE,
                    machine_id=request.machine_id,
                    target_machine_id=target.machine_id,
                    operation_ids=[operation.operation_id],
                )
            )

        return Proposal(
            request_id=request.request_id,
            negotiation_id=request.negotiation_id,
            agent=AgentType.PLANNING,
            actions=actions,
            explanation=(
                "Candidate reallocation proposed. "
                "Full scheduling validation is required."
            ),
            estimated_delay_minutes=15.0,
            feasible=True,
            round_number=request.round_number,
        )

    def _infeasible(
        self,
        request: NegotiationRequest,
        reason: str,
    ) -> Proposal:

        return Proposal(
            request_id=request.request_id,
            negotiation_id=request.negotiation_id,
            agent=AgentType.PLANNING,
            actions=[],
            explanation=reason,
            estimated_delay_minutes=0.0,
            feasible=False,
            constraints_violated=[reason],
            round_number=request.round_number,
        )
