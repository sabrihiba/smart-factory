
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from ortools.sat.python import cp_model

from optimization.resource_allocator import validate_allocation
from shared.enums import MachineStatus
from shared.schemas.machines import Machine
from shared.schemas.production import (
    ProductionOperation,
    ProductionOrder,
    ProductionSchedule,
    ScheduleAssignment,
)


class ScheduleSolverError(RuntimeError):
    """Erreur de résolution accompagnée du statut CP-SAT."""

    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status


class InfeasibleScheduleError(ValueError):
    """Erreur levée lorsqu'aucune affectation ne satisfait les contraintes."""

    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status


class ScheduleSolverLimitError(ScheduleSolverError):
    """Erreur levée lorsque le temps limite est atteint sans solution."""


def create_schedule(
    orders: list[ProductionOrder],
    operations: list[ProductionOperation],
    machines: list[Machine],
    start_time: datetime,
    max_time_seconds: float = 10.0,
) -> ProductionSchedule:
    """Calcule un planning simple avec OR-Tools CP-SAT."""

    if not orders or not operations:
        raise ValueError("Commandes et opérations requises.")

    if start_time.tzinfo is None:
        raise ValueError("start_time doit avoir un fuseau horaire.")

    if max_time_seconds <= 0:
        raise ValueError("max_time_seconds doit être strictement positif.")

    start_time = start_time.astimezone(timezone.utc)

    order_map = {o.order_id: o for o in orders}
    if len(order_map) != len(orders):
        raise ValueError("Identifiants de commandes dupliqués.")

    if len({op.operation_id for op in operations}) != len(operations):
        raise ValueError("Identifiants d'opérations dupliqués.")

    machine_map = {m.machine_id: m for m in machines}
    if len(machine_map) != len(machines):
        raise ValueError("Identifiants de machines dupliqués.")

    grouped = defaultdict(list)
    durations = {}

    for op in operations:
        if op.order_id not in order_map:
            raise ValueError(f"Commande inconnue : {op.order_id}")

        if not op.duration_minutes.is_integer():
            raise ValueError("Les durées doivent être entières en v1.")
        if op.duration_minutes <= 0:
            raise ValueError("Les durées doivent être strictement positives.")

        durations[op.operation_id] = int(op.duration_minutes)
        grouped[op.order_id].append(op)

    for order_id in order_map:
        if order_id not in grouped:
            raise ValueError(f"Aucune opération pour {order_id}")
        sequences = [op.sequence for op in grouped[order_id]]
        if len(sequences) != len(set(sequences)):
            raise ValueError(
                f"Séquences d'opérations dupliquées pour {order_id}"
            )

    # Hypothèse v1 : machines disponibles à vitesse normale.
    eligible_machines = {
        m.machine_id: m
        for m in machines
        if m.status == MachineStatus.AVAILABLE
        and m.speed_factor == 1.0
    }

    # Horizon suffisant pour exécuter les opérations en série.
    horizon = sum(durations.values())

    model = cp_model.CpModel()
    starts = {}
    ends = {}
    choices = {}
    machine_intervals = defaultdict(list)

    for op in operations:
        op_id = op.operation_id
        duration = durations[op_id]

        starts[op_id] = model.NewIntVar(
            0, horizon, f"start_{op_id}"
        )
        ends[op_id] = model.NewIntVar(
            0, horizon, f"end_{op_id}"
        )

        model.Add(ends[op_id] == starts[op_id] + duration)

        candidates = []

        for machine_id, machine in eligible_machines.items():
            if machine_id not in op.compatible_machine_ids:
                continue
            if op.operation_type not in machine.compatible_operations:
                continue

            selected = model.NewBoolVar(
                f"assign_{op_id}_{machine_id}"
            )

            interval = model.NewOptionalIntervalVar(
                starts[op_id],
                duration,
                ends[op_id],
                selected,
                f"interval_{op_id}_{machine_id}",
            )

            choices[(op_id, machine_id)] = selected
            machine_intervals[machine_id].append(interval)
            candidates.append(selected)

        if not candidates:
            raise InfeasibleScheduleError(
                "INFEASIBLE",
                f"Aucune machine admissible pour {op_id}",
            )

        model.AddExactlyOne(candidates)

    # Aucune opération simultanée sur une même machine.
    for intervals in machine_intervals.values():
        model.AddNoOverlap(intervals)

    # Respect des séquences : une étape n+1 attend l'étape n.
    for order_ops in grouped.values():
        for before in order_ops:
            for after in order_ops:
                if before.sequence < after.sequence:
                    model.Add(
                        starts[after.operation_id]
                        >= ends[before.operation_id]
                    )

    delays = []

    # Le retard d'une commande dépend de sa dernière opération.
    for order_id, order in order_map.items():
        completion = model.NewIntVar(
            0, horizon, f"completion_{order_id}"
        )

        model.AddMaxEquality(
            completion,
            [ends[op.operation_id] for op in grouped[order_id]],
        )

        if order.deadline.tzinfo is None:
            raise ValueError("Les échéances doivent être datées en UTC.")

        deadline_utc = order.deadline.astimezone(timezone.utc)
        deadline_minutes = int(
            (deadline_utc - start_time).total_seconds() // 60
        )

        maximum_delay = max(0, horizon - deadline_minutes)
        delay = model.NewIntVar(
            0, maximum_delay, f"delay_{order_id}"
        )

        model.AddMaxEquality(
            delay, [completion - deadline_minutes, 0]
        )
        delays.append(delay)

    model.Minimize(sum(delays))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max_time_seconds

    status = solver.Solve(model)

    status_name = solver.StatusName(status)

    if status == cp_model.INFEASIBLE:
        raise InfeasibleScheduleError(
            status_name,
            f"Planning infaisable : {status_name}",
        )

    if status == cp_model.MODEL_INVALID:
        raise ScheduleSolverError(
            status_name,
            f"Modèle CP-SAT invalide : {status_name}",
        )

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise ScheduleSolverLimitError(
            status_name,
            f"Aucune solution CP-SAT trouvée (statut : {status_name})",
        )

    assignments = []

    for op in operations:
        op_id = op.operation_id

        machine_id = next(
            mid
            for (oid, mid), selected in choices.items()
            if oid == op_id and solver.Value(selected) == 1
        )

        assignments.append(
            ScheduleAssignment(
                operation_id=op_id,
                order_id=op.order_id,
                machine_id=machine_id,
                start_time=start_time + timedelta(
                    minutes=solver.Value(starts[op_id])
                ),
                end_time=start_time + timedelta(
                    minutes=solver.Value(ends[op_id])
                ),
            )
        )

    assignments.sort(key=lambda a: a.start_time)

    schedule = ProductionSchedule(
        schedule_id=f"SCHEDULE-OPT-{uuid4()}",
        assignments=assignments,
        total_delay_minutes=float(
            sum(solver.Value(delay) for delay in delays)
        ),
    )

    validation_errors = validate_allocation(schedule, operations, machines)
    if validation_errors:
        raise ScheduleSolverError(
            "INVALID_SOLUTION",
            "Solution CP-SAT invalide : " + "; ".join(validation_errors),
        )

    return schedule
