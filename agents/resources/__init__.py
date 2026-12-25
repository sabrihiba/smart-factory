from optimization.resource_allocator import (
    reallocate_operation,
    validate_allocation,
)
from shared.enums import ActionType, AgentType, ProposalStatus
from shared.schemas import (
    NegotiationRequest,
    ProductionOperation,
    ProductionSchedule,
    Proposal,
    ProposedAction,
)
from shared.schemas.machines import Machine


class ResourceAgent:
    """Évalue et propose des réaffectations locales de machines."""

    def propose(
        self,
        request: NegotiationRequest,
        machines: list[Machine],
        operations: list[ProductionOperation],
        current_schedule: ProductionSchedule,
    ) -> Proposal:
        """Cherche une réaffectation sans modifier directement le planning."""
        assignments = [
            assignment
            for assignment in current_schedule.assignments
            if assignment.machine_id == request.machine_id
        ]

        if not assignments:
            return self._impossible_proposal(
                request,
                ["Aucune opération affectée à la machine indiquée."],
            )

        operation_map = {
            operation.operation_id: operation
            for operation in operations
        }

        for assignment in sorted(
            assignments,
            key=lambda item: item.start_time,
        ):
            operation_id = assignment.operation_id
            operation = operation_map.get(operation_id)
            if operation is None:
                continue

            try:
                candidate = reallocate_operation(
                    current_schedule,
                    operations,
                    machines,
                    operation_id,
                )
            except ValueError:
                continue

            target_assignment = next(
                item
                for item in candidate.assignments
                if item.operation_id == operation_id
            )

            return Proposal(
                request_id=request.request_id,
                negotiation_id=request.negotiation_id,
                agent=AgentType.RESOURCES,
                actions=[
                    ProposedAction(
                        action_type=ActionType.REALLOCATE,
                        machine_id=request.machine_id,
                        target_machine_id=target_assignment.machine_id,
                        operation_ids=[operation_id],
                    )
                ],
                proposed_schedule=candidate,
                explanation=(
                    "Réaffectation locale vers une machine compatible "
                    "sans déplacer l'horaire de l'opération."
                ),
                estimated_delay_minutes=candidate.total_delay_minutes,
                feasible=True,
                constraints_violated=[],
                status=ProposalStatus.PROPOSED,
                round_number=request.round_number,
            )

        return self._impossible_proposal(
            request,
            ["Aucune réaffectation compatible n'est disponible."],
        )

    def validate_proposal(
        self,
        proposal: Proposal,
        machines: list[Machine],
        operations: list[ProductionOperation],
        current_schedule: ProductionSchedule,
    ) -> bool:
        """Valide la proposition sans appliquer les actions au système."""
        del current_schedule

        if (
            proposal.agent not in {AgentType.PLANNING, AgentType.RESOURCES}
            or not proposal.feasible
        ):
            return False

        if proposal.proposed_schedule is None:
            return False

        return not validate_allocation(
            proposal.proposed_schedule,
            operations,
            machines,
        )

    @staticmethod
    def _impossible_proposal(
        request: NegotiationRequest,
        violations: list[str],
    ) -> Proposal:
        return Proposal(
            request_id=request.request_id,
            negotiation_id=request.negotiation_id,
            agent=AgentType.RESOURCES,
            actions=[],
            proposed_schedule=None,
            explanation="Aucune réaffectation faisable n'a pu etre proposée.",
            estimated_delay_minutes=0,
            feasible=False,
            constraints_violated=violations,
            status=ProposalStatus.REJECTED,
            round_number=request.round_number,
        )