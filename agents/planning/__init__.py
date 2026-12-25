from datetime import timezone

from optimization.resource_allocator import validate_allocation
from optimization.scheduler import (
    InfeasibleScheduleError,
    ScheduleSolverError,
    ScheduleSolverLimitError,
    create_schedule,
)
from shared.enums import ActionType, AgentType, ProposalStatus
from shared.schemas import (
    NegotiationRequest,
    ProductionOperation,
    ProductionOrder,
    ProductionSchedule,
    Proposal,
    ProposedAction,
)
from shared.schemas.machines import Machine


class PlanningAgent:
    """Produit une proposition de planning déterministe sans appliquer la décision."""

    def __init__(self, max_time_seconds: float = 10.0):
        self.max_time_seconds = max_time_seconds

    def propose(
        self,
        request: NegotiationRequest,
        orders: list[ProductionOrder],
        operations: list[ProductionOperation],
        machines: list[Machine],
        current_schedule: ProductionSchedule,
    ) -> Proposal:
        """Construit une proposition CP-SAT ou retourne une impossibilité explicite."""
        del current_schedule

        if request.timestamp.tzinfo is None:
            return self._impossible_proposal(
                request,
                ["La date de la demande doit contenir un fuseau horaire."],
            )

        start_time = request.timestamp.astimezone(timezone.utc)

        try:
            schedule = create_schedule(
                orders=orders,
                operations=operations,
                machines=machines,
                start_time=start_time,
                max_time_seconds=self.max_time_seconds,
            )
        except (
            InfeasibleScheduleError,
            ScheduleSolverLimitError,
            ScheduleSolverError,
            ValueError,
        ) as exc:
            return self._impossible_proposal(
                request,
                [str(exc)],
            )

        validation_errors = validate_allocation(schedule, operations, machines)
        if validation_errors:
            return self._impossible_proposal(request, validation_errors)

        return Proposal(
            request_id=request.request_id,
            negotiation_id=request.negotiation_id,
            agent=AgentType.PLANNING,
            actions=[
                ProposedAction(
                    action_type=ActionType.RESCHEDULE,
                    machine_id=request.machine_id,
                    operation_ids=[
                        assignment.operation_id
                        for assignment in schedule.assignments
                    ],
                )
            ],
            proposed_schedule=schedule,
            explanation=(
                "Planning CP-SAT optimisant le retard total des commandes "
                "avec les machines actuellement admissibles."
            ),
            estimated_delay_minutes=schedule.total_delay_minutes,
            feasible=True,
            constraints_violated=[],
            status=ProposalStatus.PROPOSED,
            round_number=request.round_number,
        )

    @staticmethod
    def _impossible_proposal(
        request: NegotiationRequest,
        violations: list[str],
    ) -> Proposal:
        return Proposal(
            request_id=request.request_id,
            negotiation_id=request.negotiation_id,
            agent=AgentType.PLANNING,
            actions=[],
            proposed_schedule=None,
            explanation="Aucun planning faisable n'a pu etre calcule.",
            estimated_delay_minutes=0,
            feasible=False,
            constraints_violated=violations,
            status=ProposalStatus.REJECTED,
            round_number=request.round_number,
        )