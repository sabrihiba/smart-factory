
from datetime import datetime, timedelta, timezone

import pytest

from optimization.resource_allocator import (
    reallocate_operation,
    validate_allocation,
)
from shared.enums import MachineStatus
from shared.schemas.machines import Machine
from shared.schemas.production import (
    ProductionOperation,
    ProductionSchedule,
    ScheduleAssignment,
)

START = datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)


def scenario():
    machines = [
        Machine(
            machine_id="M1",
            name="Assemblage",
            station="A",
            compatible_operations=["assembly"],
            capacity=100,
        ),
        Machine(
            machine_id="M2",
            name="Test",
            station="B",
            status=MachineStatus.UNAVAILABLE,
            compatible_operations=["testing"],
            capacity=100,
        ),
        Machine(
            machine_id="M3",
            name="Polyvalente",
            station="C",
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
    ]

    def assign(op_id, machine_id, start, end):
        return ScheduleAssignment(
            operation_id=op_id,
            order_id="CMD1",
            machine_id=machine_id,
            start_time=START + timedelta(minutes=start),
            end_time=START + timedelta(minutes=end),
        )

    schedule = ProductionSchedule(
        schedule_id="SCH-001",
        assignments=[
            assign("OP1", "M1", 0, 30),
            assign("OP2", "M2", 30, 50),
        ],
    )

    return schedule, operations, machines


def test_detects_unavailable_machine():
    schedule, operations, machines = scenario()

    errors = validate_allocation(
        schedule, operations, machines
    )

    assert any("non disponible" in e for e in errors)


def test_reallocates_to_compatible_machine():
    schedule, operations, machines = scenario()

    result = reallocate_operation(
        schedule, operations, machines, "OP2"
    )

    new_assignment = next(
        a for a in result.assignments
        if a.operation_id == "OP2"
    )

    assert new_assignment.machine_id == "M3"
    assert validate_allocation(result, operations, machines) == []


def test_preserves_original_schedule():
    schedule, operations, machines = scenario()

    reallocate_operation(
        schedule, operations, machines, "OP2"
    )

    original = next(
        a for a in schedule.assignments
        if a.operation_id == "OP2"
    )

    assert original.machine_id == "M2"


def test_refuses_when_no_alternative():
    schedule, operations, machines = scenario()

    machines[2].status = MachineStatus.UNAVAILABLE

    with pytest.raises(ValueError, match="Aucune réaffectation"):
        reallocate_operation(
            schedule, operations, machines, "OP2"
        )


def test_detects_wrong_duration():
    schedule, operations, machines = scenario()

    schedule.assignments[0].end_time = (
        START + timedelta(minutes=10)
    )

    errors = validate_allocation(
        schedule, operations, machines
    )

    assert any("Durée incorrecte" in e for e in errors)
