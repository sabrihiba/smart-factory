from dataclasses import dataclass
from datetime import timedelta
from math import isfinite

from orchestration.state import IndustrialState
from shared.enums import ActionType, MachineStatus, Severity
from shared.schemas import Proposal


@dataclass(frozen=True)
class NegotiationPolicy:
    max_rounds: int = 2
    timeout: float = 20.0
    delay_weight: float = 1.0
    workload_weight: float = 0.05
    capacity_weight: float = 0.01

    def __post_init__(self) -> None:
        if (
            not 1 <= self.max_rounds <= 10
            or not isfinite(self.timeout)
            or self.timeout <= 0
        ):
            raise ValueError(
                "Use 1–10 rounds and a positive finite negotiation timeout."
            )
        weights = (self.delay_weight, self.workload_weight, self.capacity_weight)
        if any(not isfinite(weight) or weight < 0 for weight in weights):
            raise ValueError("Arbitration weights must be finite and nonnegative.")


def allocation(proposal: Proposal) -> tuple:
    return tuple(
        sorted(
            (operation, action.target_machine_id or "")
            for action in proposal.actions
            for operation in action.operation_ids
        )
    )


def rank_proposals(
    state: IndustrialState, proposals: list[Proposal], policy: NegotiationPolicy
) -> list[Proposal]:
    """Filter on hard constraints, then rank the remaining agent proposals."""
    machines = {item.machine_id: item for item in state["machines"]}
    orders = {item.order_id: item for item in state["orders"]}
    operations = {item.operation_id: item for item in state["operations"]}
    assignments = {
        item.operation_id: item for item in state["current_schedule"].assignments
    }
    alert = state["alert"]
    scored: list[tuple[float, tuple, Proposal]] = []
    for proposal in proposals:
        if (
            not proposal.feasible
            or not proposal.actions
            or not isfinite(proposal.estimated_delay_minutes)
        ):
            continue
        if (
            proposal.constraints_violated
            or proposal.estimated_delay_minutes < 0
            or alert is None
        ):
            continue
        moved = dict(allocation(proposal))
        if not moved or len(moved) != sum(
            len(action.operation_ids) for action in proposal.actions
        ):
            continue
        if any(
            action.action_type != ActionType.REALLOCATE
            or action.machine_id != alert.machine_id
            or not action.operation_ids
            or action.speed_factor is not None
            for action in proposal.actions
        ):
            continue
        candidate = proposal.proposed_schedule or state["current_schedule"]
        by_operation = {item.operation_id: item for item in candidate.assignments}
        if (
            len(by_operation) != len(candidate.assignments)
            or by_operation.keys() != assignments.keys()
        ):
            continue
        targets = []
        valid = True
        intervals: dict[str, list[tuple]] = {}
        for operation_id, original in assignments.items():
            item = by_operation[operation_id]
            target_id = moved.get(operation_id, original.machine_id)
            if operation_id in moved:
                target = machines.get(target_id)
                operation = operations.get(operation_id)
                order = orders.get(original.order_id)
                if (
                    target is None
                    or operation is None
                    or order is None
                    or target_id == alert.machine_id
                    or original.machine_id != alert.machine_id
                    or operation.order_id != original.order_id
                    or item.order_id != original.order_id
                    or target.status != MachineStatus.AVAILABLE
                    or target.severity != Severity.NORMAL
                    or target.speed_factor <= 0
                    or target_id not in operation.compatible_machine_ids
                    or operation.operation_type not in target.compatible_operations
                    or proposal.proposed_schedule is not None
                    and item.machine_id != target_id
                ):
                    valid = False
                    break
                try:
                    delay = (
                        0
                        if proposal.proposed_schedule
                        else proposal.estimated_delay_minutes
                    )
                    if (
                        item.end_time - item.start_time
                        < timedelta(minutes=operation.duration_minutes)
                        or item.end_time + timedelta(minutes=delay) > order.deadline
                    ):
                        valid = False
                        break
                except (OverflowError, TypeError, ValueError):
                    valid = False
                    break
                targets.append(target)
            elif item != original:
                valid = False
                break
            intervals.setdefault(target_id, []).append((item.start_time, item.end_time))
        if not valid or len(targets) != len(moved):
            continue
        try:
            for windows in intervals.values():
                windows.sort()
                if any(left[1] > right[0] for left, right in zip(windows, windows[1:])):
                    valid = False
                    break
        except TypeError:
            valid = False
        if not valid:
            continue
        score = (
            policy.delay_weight * proposal.estimated_delay_minutes
            + policy.workload_weight
            * sum(machine.workload for machine in targets)
            / len(targets)
            - policy.capacity_weight
            * sum(machine.capacity * machine.speed_factor for machine in targets)
            / len(targets)
        )
        if isfinite(score):
            scored.append(
                (
                    score,
                    (allocation(proposal), proposal.agent.value, proposal.proposal_id),
                    proposal,
                )
            )
    return [entry[2] for entry in sorted(scored, key=lambda entry: entry[:2])]
