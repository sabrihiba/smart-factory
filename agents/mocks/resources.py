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
    ProductionSchedule,
    Proposal,
    ProposedAction,
)


class MockResourceAgent:
    def __init__(self):
        self.name = "Mock Resource Agent"

    def propose(
        self,
        request: NegotiationRequest,
        machines: list[Machine],
        operations: list[ProductionOperation],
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
                    "No suitable resource available.",
                )

            target = max(
                candidates,
                key=lambda machine: machine.capacity * machine.speed_factor,
            )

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
            agent=AgentType.RESOURCES,
            actions=actions,
            explanation=(
                "Candidate resources selected according to effective capacity."
            ),
            estimated_delay_minutes=10.0,
            feasible=True,
            round_number=request.round_number,
        )

    def validate_proposal(
        self,
        proposal: Proposal,
        machines: list[Machine],
        operations: list[ProductionOperation],
        current_schedule: ProductionSchedule,
    ) -> bool:

        if not proposal.feasible or not proposal.actions:
            return False

        machines_by_id = {machine.machine_id: machine for machine in machines}

        operations_by_id = {
            operation.operation_id: operation for operation in operations
        }

        assignments_by_operation = {
            assignment.operation_id: assignment
            for assignment in current_schedule.assignments
        }

        seen_operations = set()

        for action in proposal.actions:
            if action.action_type != ActionType.REALLOCATE:
                return False

            if not action.operation_ids:
                return False

            target = machines_by_id.get(action.target_machine_id)

            if target is None:
                return False

            if target.machine_id == action.machine_id:
                return False

            if target.status != MachineStatus.AVAILABLE:
                return False

            if target.severity != Severity.NORMAL:
                return False

            if target.speed_factor <= 0:
                return False

            for operation_id in action.operation_ids:
                if operation_id in seen_operations:
                    return False

                seen_operations.add(operation_id)

                operation = operations_by_id.get(operation_id)

                assignment = assignments_by_operation.get(operation_id)

                if operation is None or assignment is None:
                    return False

                if assignment.machine_id != action.machine_id:
                    return False

                if target.machine_id not in operation.compatible_machine_ids:
                    return False

                if operation.operation_type not in target.compatible_operations:
                    return False

        return True

    def _infeasible(
        self,
        request: NegotiationRequest,
        reason: str,
    ) -> Proposal:

        return Proposal(
            request_id=request.request_id,
            negotiation_id=request.negotiation_id,
            agent=AgentType.RESOURCES,
            actions=[],
            explanation=reason,
            estimated_delay_minutes=0.0,
            feasible=False,
            constraints_violated=[reason],
            round_number=request.round_number,
        )
