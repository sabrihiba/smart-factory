
from datetime import datetime, timedelta, timezone

import pytest

from optimization.dynamic_replanner import replan_after_incident
from shared.enums import MachineStatus
from shared.schemas.machines import Machine
from shared.schemas.production import (
    ProductionOperation,
    ProductionOrder,
    ProductionSchedule,
    ScheduleAssignment,
)

START = datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)
INCIDENT_TIME = START + timedelta(minutes=30)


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

    orders = [
        ProductionOrder(
            order_id="CMD1",
            product_type="A",
            quantity=10,
            deadline=START + timedelta(minutes=60),
        ),
        ProductionOrder(
            order_id="CMD2",
            product_type="B",
            quantity=5,
            deadline=START + timedelta(minutes=60),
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

    def assign(op_id, order_id, machine_id, start, end):
        return ScheduleAssignment(
            operation_id=op_id,
            order_id=order_id,
            machine_id=machine_id,
            start_time=START + timedelta(minutes=start),
            end_time=START + timedelta(minutes=end),
        )

    current = ProductionSchedule(
        schedule_id="SCH-INITIAL",
        assignments=[
            assign("OP1", "CMD1", "M1", 0, 30),
            assign("OP2", "CMD1", "M2", 30, 50),
            assign("OP3", "CMD2", "M1", 30, 45),
        ],
    )

    return orders, operations, machines, current


def run_replanner():
    orders, operations, machines, current = scenario()

    result = replan_after_incident(
        orders=orders,
        operations=operations,
        machines=machines,
        current_schedule=current,
        incident_machine_id="M2",
        completed_operation_ids={"OP1"},
        now=INCIDENT_TIME,
    )

    return result, current, machines


def test_preserves_completed_operation():
    result, current, _ = run_replanner()

    old = next(
        a for a in current.assignments
        if a.operation_id == "OP1"
    )
    new = next(
        a for a in result.assignments
        if a.operation_id == "OP1"
    )

    assert old == new


def test_excludes_failed_machine_for_remaining_work():
    result, _, _ = run_replanner()

    op2 = next(
        a for a in result.assignments
        if a.operation_id == "OP2"
    )

    assert op2.machine_id == "M3"


def test_preserves_all_operations():
    result, _, _ = run_replanner()

    assert {a.operation_id for a in result.assignments} == {
        "OP1", "OP2", "OP3"
    }


def test_replanned_operations_start_after_incident():
    result, _, _ = run_replanner()

    for assignment in result.assignments:
        if assignment.operation_id != "OP1":
            assert assignment.start_time >= INCIDENT_TIME


def test_does_not_mutate_original_machine():
    _, _, machines = run_replanner()

    m2 = next(m for m in machines if m.machine_id == "M2")

    assert m2.status == MachineStatus.AVAILABLE


def test_rejects_operation_already_in_progress():
    orders, operations, machines, current = scenario()

    with pytest.raises(ValueError, match="déjà commencée"):
        replan_after_incident(
            orders=orders,
            operations=operations,
            machines=machines,
            current_schedule=current,
            incident_machine_id="M2",
            completed_operation_ids=set(),
            now=START + timedelta(minutes=20),
        )


def test_rejects_unknown_completed_operation():
    orders, operations, machines, current = scenario()

    with pytest.raises(ValueError, match="inconnue"):
        replan_after_incident(
            orders=orders,
            operations=operations,
            machines=machines,
            current_schedule=current,
            incident_machine_id="M2",
            completed_operation_ids={"OP999"},
            now=INCIDENT_TIME,
        )


def test_preserves_machine_conflict_free_global_plan():
    result, _, _ = run_replanner()

    ordered = sorted(
        result.assignments,
        key=lambda assignment: assignment.start_time,
    )

    for index, first in enumerate(ordered):
        for second in ordered[index + 1:]:
            if first.machine_id == second.machine_id:
                assert (
                    first.end_time <= second.start_time
                    or second.end_time <= first.start_time
                )
