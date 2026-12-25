
from collections import defaultdict
from datetime import datetime, timezone
from uuid import uuid4

from optimization.resource_allocator import validate_allocation
from optimization.scheduler import create_schedule
from shared.enums import MachineStatus
from shared.schemas.machines import Machine
from shared.schemas.production import (
    ProductionOperation,
    ProductionOrder,
    ProductionSchedule,
)


def replan_after_incident(
    orders: list[ProductionOrder],
    operations: list[ProductionOperation],
    machines: list[Machine],
    current_schedule: ProductionSchedule,
    incident_machine_id: str,
    completed_operation_ids: set[str],
    now: datetime,
) -> ProductionSchedule:
    """Replanifie les opérations restantes après un incident."""

    if now.tzinfo is None:
        raise ValueError("now doit avoir un fuseau horaire.")

    now = now.astimezone(timezone.utc)

    operation_map = {op.operation_id: op for op in operations}
    order_map = {order.order_id: order for order in orders}

    if len(operation_map) != len(operations):
        raise ValueError("Identifiants d'opérations dupliqués.")

    if len(order_map) != len(orders):
        raise ValueError("Identifiants de commandes dupliqués.")

    if not any(
        m.machine_id == incident_machine_id for m in machines
    ):
        raise ValueError("Machine concernée par l'incident inconnue.")

    # Le planning initial doit contenir toutes les opérations.
    original_assignments = {
        a.operation_id: a for a in current_schedule.assignments
    }

    if (
        len(original_assignments) != len(current_schedule.assignments)
        or set(original_assignments) != set(operation_map)
    ):
        raise ValueError("Planning initial incomplet ou dupliqué.")

    if not completed_operation_ids.issubset(operation_map):
        raise ValueError("Opération terminée inconnue.")

    for op in operations:
        if op.order_id not in order_map:
            raise ValueError("Commande inconnue dans les opérations.")

    # Conserver les opérations déjà terminées.
    completed = []
    remaining = []
    effectively_completed_ids = set(completed_operation_ids)

    for op in operations:
        assignment = original_assignments[op.operation_id]

        if assignment.order_id != op.order_id:
            raise ValueError("Commande incohérente dans le planning.")

        is_completed = (
            op.operation_id in completed_operation_ids
            or assignment.end_time <= now
        )

        if is_completed:
            if assignment.end_time > now:
                raise ValueError(
                    "Une opération déclarée terminée finit après now."
                )

            completed.append(assignment)
            effectively_completed_ids.add(op.operation_id)
        else:
            # Hypothèse v1 : aucune opération en cours
            # ne peut être interrompue ou transférée.
            if assignment.start_time < now:
                raise ValueError(
                    "Une opération non terminée est déjà commencée."
                )

            remaining.append(op)

    # Marquer la machine concernée comme indisponible
    # sans modifier les objets d'origine.
    updated_machines = [
        machine.model_copy(
            update={"status": MachineStatus.UNAVAILABLE}
        )
        if machine.machine_id == incident_machine_id
        else machine.model_copy()
        for machine in machines
    ]

    # Recalculer uniquement les opérations restantes.
    pending_assignments = []

    if remaining:
        remaining_order_ids = {op.order_id for op in remaining}

        remaining_orders = [
            order for order in orders
            if order.order_id in remaining_order_ids
        ]

        new_partial_schedule = create_schedule(
            orders=remaining_orders,
            operations=remaining,
            machines=updated_machines,
            start_time=now,
        )

        errors = validate_allocation(
            new_partial_schedule,
            remaining,
            updated_machines,
        )

        if errors:
            raise ValueError(
                "Planning recalculé invalide : " + "; ".join(errors)
            )

        pending_assignments = new_partial_schedule.assignments

    # Fusionner l'historique et le nouveau planning.
    all_assignments = sorted(
        completed + pending_assignments,
        key=lambda a: a.start_time,
    )

    # Vérifier les conflits globaux sur toute la fusion historique/replanning.
    assignments_by_machine = defaultdict(list)
    assignments_by_operation = {
        assignment.operation_id: assignment
        for assignment in all_assignments
    }

    if len(assignments_by_operation) != len(all_assignments):
        raise ValueError("Planning replanifié dupliqué.")

    for assignment in all_assignments:
        if assignment.machine_id == incident_machine_id:
            if assignment.operation_id not in effectively_completed_ids:
                raise ValueError(
                    "Une opération replanifiée utilise la machine incidente."
                )
        assignments_by_machine[assignment.machine_id].append(assignment)

    for machine_id, machine_assignments in assignments_by_machine.items():
        ordered = sorted(
            machine_assignments,
            key=lambda assignment: assignment.start_time,
        )
        for before, after in zip(ordered, ordered[1:]):
            if before.end_time > after.start_time:
                raise ValueError(
                    f"Conflit temporel sur la machine {machine_id}."
                )

    operations_by_order = defaultdict(list)
    for operation in operations:
        operations_by_order[operation.order_id].append(operation)

    for order_operations in operations_by_order.values():
        ordered_operations = sorted(
            order_operations,
            key=lambda operation: operation.sequence,
        )
        if len({op.sequence for op in ordered_operations}) != len(
            ordered_operations
        ):
            raise ValueError("Séquences d'opérations dupliquées.")

        for before, after in zip(
            ordered_operations,
            ordered_operations[1:],
        ):
            before_assignment = assignments_by_operation[
                before.operation_id
            ]
            after_assignment = assignments_by_operation[
                after.operation_id
            ]
            if before_assignment.end_time > after_assignment.start_time:
                raise ValueError(
                    "Conflit de précédence après replanification."
                )

    # Recalculer le retard de chaque commande complète.
    total_delay = 0.0

    for order in orders:
        order_assignments = [
            a for a in all_assignments
            if a.order_id == order.order_id
        ]

        if not order_assignments:
            raise ValueError(
                f"Aucune opération pour {order.order_id}"
            )

        if order.deadline.tzinfo is None:
            raise ValueError("Échéance sans fuseau horaire.")

        completion_time = max(
            a.end_time for a in order_assignments
        )

        delay_minutes = max(
            0.0,
            (
                completion_time
                - order.deadline.astimezone(timezone.utc)
            ).total_seconds() / 60,
        )

        total_delay += delay_minutes

    return ProductionSchedule(
        schedule_id=f"SCHEDULE-REPLAN-{uuid4()}",
        assignments=all_assignments,
        total_delay_minutes=total_delay,
    )
