
from datetime import datetime, timedelta, timezone

from shared.enums import MachineStatus
from shared.schemas.machines import Machine
from shared.schemas.production import (
    ProductionOperation,
    ProductionSchedule,
    ScheduleAssignment,
)


def validate_schedule(schedule, operations, machines):
    """Vérifie les contraintes de base d'un planning."""
    errors = []

    machine_map = {m.machine_id: m for m in machines}
    operation_map = {op.operation_id: op for op in operations}

    # 1. Vérifier les machines et leur compatibilité.
    for assignment in schedule.assignments:
        machine = machine_map.get(assignment.machine_id)
        operation = operation_map.get(assignment.operation_id)

        if machine is None or operation is None:
            errors.append("Machine ou opération inconnue.")
            continue

        if machine.status == MachineStatus.UNAVAILABLE:
            errors.append(
                f"{machine.machine_id} est indisponible."
            )

        if machine.machine_id not in operation.compatible_machine_ids:
            errors.append(
                f"{machine.machine_id} incompatible avec "
                f"{operation.operation_id}."
            )

    # 2. Vérifier les chevauchements sur chaque machine.
    assignments = schedule.assignments

    for i, first in enumerate(assignments):
        for second in assignments[i + 1:]:
            if first.machine_id != second.machine_id:
                continue

            overlap = (
                first.start_time < second.end_time
                and second.start_time < first.end_time
            )

            if overlap:
                errors.append(
                    f"Chevauchement sur {first.machine_id}."
                )

    # 3. Vérifier l'ordre des opérations d'une commande.
    for first_op in operations:
        for second_op in operations:
            if first_op.order_id != second_op.order_id:
                continue

            if second_op.sequence != first_op.sequence + 1:
                continue

            first_assignment = next(
                (a for a in assignments
                 if a.operation_id == first_op.operation_id),
                None,
            )
            second_assignment = next(
                (a for a in assignments
                 if a.operation_id == second_op.operation_id),
                None,
            )

            if first_assignment and second_assignment:
                if first_assignment.end_time > second_assignment.start_time:
                    errors.append(
                        f"Ordre non respecté : "
                        f"{first_op.operation_id} avant "
                        f"{second_op.operation_id}."
                    )

    return errors


# Configuration des machines.
machines = [
    Machine(
        machine_id="M1",
        name="Assemblage 1",
        station="Assembly",
        status=MachineStatus.AVAILABLE,
        compatible_operations=["assembly"],
        capacity=100,
    ),
    Machine(
        machine_id="M2",
        name="Test 1",
        station="Testing",
        status=MachineStatus.UNAVAILABLE,
        compatible_operations=["testing"],
        capacity=100,
    ),
    Machine(
        machine_id="M3",
        name="Machine polyvalente",
        station="Mixed",
        status=MachineStatus.AVAILABLE,
        compatible_operations=["assembly", "testing"],
        capacity=100,
    ),
]

operations = [
    ProductionOperation(
        operation_id="OP1",
        order_id="CMD1",
        operation_type="assembly",
        sequence=1,
        duration_minutes=30,
        compatible_machine_ids=["M1", "M3"],
    ),
    ProductionOperation(
        operation_id="OP2",
        order_id="CMD1",
        operation_type="testing",
        sequence=2,
        duration_minutes=20,
        compatible_machine_ids=["M2", "M3"],
    ),
    ProductionOperation(
        operation_id="OP3",
        order_id="CMD2",
        operation_type="assembly",
        sequence=1,
        duration_minutes=15,
        compatible_machine_ids=["M1"],
    ),
]

start = datetime(2026, 12, 11, 8, 0, tzinfo=timezone.utc)


def assignment(operation_id, order_id, machine_id, start_min, end_min):
    return ScheduleAssignment(
        operation_id=operation_id,
        order_id=order_id,
        machine_id=machine_id,
        start_time=start + timedelta(minutes=start_min),
        end_time=start + timedelta(minutes=end_min),
    )


valid_schedule = ProductionSchedule(
    schedule_id="SCHEDULE-001",
    assignments=[
        assignment("OP1", "CMD1", "M1", 0, 30),
        assignment("OP2", "CMD1", "M3", 30, 50),
        assignment("OP3", "CMD2", "M1", 30, 45),
    ],
)

invalid_schedule = ProductionSchedule(
    schedule_id="SCHEDULE-002",
    assignments=[
        assignment("OP1", "CMD1", "M1", 0, 30),
        assignment("OP2", "CMD1", "M2", 30, 50),
        assignment("OP3", "CMD2", "M1", 20, 35),
    ],
)

for schedule in [valid_schedule, invalid_schedule]:
    errors = validate_schedule(schedule, operations, machines)

    print(f"\nPlanning : {schedule.schedule_id}")
    print("Valide :", not errors)

    for error in errors:
        print("-", error)

assert not validate_schedule(valid_schedule, operations, machines)
assert validate_schedule(invalid_schedule, operations, machines)
