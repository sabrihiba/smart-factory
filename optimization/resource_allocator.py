
from collections import Counter, defaultdict

from shared.enums import MachineStatus
from shared.schemas.machines import Machine
from shared.schemas.production import (
    ProductionOperation,
    ProductionSchedule,
)


def validate_allocation(
    schedule: ProductionSchedule,
    operations: list[ProductionOperation],
    machines: list[Machine],
) -> list[str]:
    """Retourne les violations du planning, ou [] si valide."""
    errors = []

    machine_map = {m.machine_id: m for m in machines}
    operation_map = {op.operation_id: op for op in operations}

    if len(machine_map) != len(machines):
        errors.append("Identifiants de machines dupliqués.")

    if len(operation_map) != len(operations):
        errors.append("Identifiants d'opérations dupliqués.")

    assignments_by_op = defaultdict(list)
    assignments_by_machine = defaultdict(list)

    for assignment in schedule.assignments:
        op_id = assignment.operation_id
        machine_id = assignment.machine_id

        assignments_by_op[op_id].append(assignment)
        assignments_by_machine[machine_id].append(assignment)

        op = operation_map.get(op_id)
        machine = machine_map.get(machine_id)

        if op is None:
            errors.append(f"Opération inconnue : {op_id}")
            continue

        if assignment.order_id != op.order_id:
            errors.append(f"Commande incohérente : {op_id}")

        if machine is None:
            errors.append(f"Machine inconnue : {machine_id}")
            continue

        if machine.status != MachineStatus.AVAILABLE:
            errors.append(f"Machine non disponible : {machine_id}")

        if machine.speed_factor != 1.0:
            errors.append(f"Vitesse non prise en charge : {machine_id}")

        if machine_id not in op.compatible_machine_ids:
            errors.append(f"Machine incompatible : {op_id}")

        if op.operation_type not in machine.compatible_operations:
            errors.append(f"Type incompatible : {op_id}")

        actual_minutes = (
            assignment.end_time - assignment.start_time
        ).total_seconds() / 60

        if abs(actual_minutes - op.duration_minutes) > 1e-6:
            errors.append(f"Durée incorrecte : {op_id}")

    # Chaque opération doit être affectée exactement une fois.
    counts = Counter(
        a.operation_id for a in schedule.assignments
    )

    for op in operations:
        if counts[op.operation_id] != 1:
            errors.append(
                f"Affectation absente ou dupliquée : {op.operation_id}"
            )

    # Vérifier les chevauchements sur chaque machine.
    for machine_id, assignments in assignments_by_machine.items():
        ordered = sorted(assignments, key=lambda a: a.start_time)

        for first, second in zip(ordered, ordered[1:]):
            if first.end_time > second.start_time:
                errors.append(
                    f"Chevauchement sur {machine_id}"
                )

    # Vérifier les séquences des opérations d'une commande.
    operations_by_order = defaultdict(list)

    for op in operations:
        operations_by_order[op.order_id].append(op)

    for order_ops in operations_by_order.values():
        ordered = sorted(order_ops, key=lambda op: op.sequence)

        if len({op.sequence for op in ordered}) != len(ordered):
            errors.append("Séquences d'opérations dupliquées.")

        for before, after in zip(ordered, ordered[1:]):
            before_assignments = assignments_by_op[before.operation_id]
            after_assignments = assignments_by_op[after.operation_id]

            if len(before_assignments) != 1:
                continue
            if len(after_assignments) != 1:
                continue

            if (
                before_assignments[0].end_time
                > after_assignments[0].start_time
            ):
                errors.append(
                    f"Précédence non respectée : "
                    f"{before.operation_id} -> {after.operation_id}"
                )

    return errors


def reallocate_operation(
    schedule: ProductionSchedule,
    operations: list[ProductionOperation],
    machines: list[Machine],
    operation_id: str,
) -> ProductionSchedule:
    """Cherche une autre machine sans déplacer les horaires."""

    targets = [
        a for a in schedule.assignments
        if a.operation_id == operation_id
    ]

    if len(targets) != 1:
        raise ValueError(
            "L'opération doit avoir une seule affectation."
        )

    target = targets[0]

    operation = next(
        (op for op in operations if op.operation_id == operation_id),
        None,
    )

    if operation is None:
        raise ValueError("Opération inconnue.")

    # Recherche déterministe : machines classées par identifiant.
    for machine in sorted(machines, key=lambda m: m.machine_id):
        if machine.machine_id == target.machine_id:
            continue

        if machine.status != MachineStatus.AVAILABLE:
            continue

        if machine.speed_factor != 1.0:
            continue

        if machine.machine_id not in operation.compatible_machine_ids:
            continue

        if operation.operation_type not in machine.compatible_operations:
            continue

        replacement = target.model_copy(
            update={"machine_id": machine.machine_id}
        )

        new_assignments = [
            replacement if a.operation_id == operation_id else a
            for a in schedule.assignments
        ]

        candidate = schedule.model_copy(
            update={
                "schedule_id": f"{schedule.schedule_id}-REALLOCATED",
                "assignments": new_assignments,
            }
        )

        if not validate_allocation(candidate, operations, machines):
            return candidate

    raise ValueError(
        "Aucune réaffectation réalisable sur le créneau actuel."
    )
