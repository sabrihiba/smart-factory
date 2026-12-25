
from datetime import datetime, timedelta, timezone

import pytest

from optimization.scheduler import (
    InfeasibleScheduleError,
    ScheduleSolverError,
    ScheduleSolverLimitError,
    create_schedule,
)
from shared.enums import MachineStatus
from shared.schemas.machines import Machine
from shared.schemas.production import (
    ProductionOperation,
    ProductionOrder,
)

START = datetime(2026, 12, 11, 8, 0, tzinfo=timezone.utc)


def make_machine(machine_id, operations, status=MachineStatus.AVAILABLE):
    return Machine(
        machine_id=machine_id,
        name=machine_id,
        station="Production",
        status=status,
        compatible_operations=operations,
        capacity=100,
    )


def make_operation(op_id, order_id, kind, seq, duration, machines):
    return ProductionOperation(
        operation_id=op_id,
        order_id=order_id,
        operation_type=kind,
        sequence=seq,
        duration_minutes=duration,
        compatible_machine_ids=machines,
    )


def scenario():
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
        make_operation(
            "OP1", "CMD1", "assembly", 1, 30, ["M1", "M3"]
        ),
        make_operation(
            "OP2", "CMD1", "testing", 2, 20, ["M2", "M3"]
        ),
        make_operation(
            "OP3", "CMD2", "assembly", 1, 15, ["M1"]
        ),
    ]

    machines = [
        make_machine("M1", ["assembly"]),
        make_machine(
            "M2", ["testing"], MachineStatus.UNAVAILABLE
        ),
        make_machine("M3", ["assembly", "testing"]),
    ]

    return orders, operations, machines


def test_schedule_assigns_every_operation():
    orders, operations, machines = scenario()

    schedule = create_schedule(
        orders, operations, machines, START
    )

    assert len(schedule.assignments) == 3

    assert {a.operation_id for a in schedule.assignments} == {
        "OP1", "OP2", "OP3"
    }


def test_schedule_respects_machine_availability():
    orders, operations, machines = scenario()

    schedule = create_schedule(
        orders, operations, machines, START
    )

    assert all(
        a.machine_id != "M2" for a in schedule.assignments
    )


def test_schedule_respects_precedence():
    orders, operations, machines = scenario()

    schedule = create_schedule(
        orders, operations, machines, START
    )

    assignments = {
        a.operation_id: a for a in schedule.assignments
    }

    assert (
        assignments["OP2"].start_time
        >= assignments["OP1"].end_time
    )


def test_schedule_has_no_overlaps():
    orders, operations, machines = scenario()

    schedule = create_schedule(
        orders, operations, machines, START
    )

    for i, first in enumerate(schedule.assignments):
        for second in schedule.assignments[i + 1:]:
            if first.machine_id == second.machine_id:
                assert (
                    first.end_time <= second.start_time
                    or second.end_time <= first.start_time
                )


def test_schedule_minimizes_delay():
    orders, operations, machines = scenario()

    schedule = create_schedule(
        orders, operations, machines, START
    )

    assert schedule.total_delay_minutes == 0


def test_schedule_rejects_no_compatible_machine():
    orders, operations, machines = scenario()

    machines = [
        machine for machine in machines
        if machine.machine_id != "M3"
    ]

    with pytest.raises(ValueError, match="Aucune machine"):
        create_schedule(orders, operations, machines, START)


def test_schedule_rejects_infeasible_instance():
    orders, operations, machines = scenario()

    machines = [
        make_machine(
            "M1",
            ["assembly"],
            MachineStatus.UNAVAILABLE,
        )
    ]

    for operation in operations:
        operation.compatible_machine_ids = ["M1"]

    with pytest.raises(InfeasibleScheduleError) as exc_info:
        create_schedule(orders, operations, machines, START)

    assert exc_info.value.status == "INFEASIBLE"


def test_schedule_rejects_invalid_time_limit():
    orders, operations, machines = scenario()

    with pytest.raises(ValueError, match="strictement positif"):
        create_schedule(
            orders,
            operations,
            machines,
            START,
            max_time_seconds=0,
        )


def test_schedule_rejects_duplicate_sequences():
    orders, operations, machines = scenario()
    operations[1].sequence = operations[0].sequence

    with pytest.raises(ValueError, match="Séquences.*dupliquées"):
        create_schedule(orders, operations, machines, START)


def test_schedule_generates_unique_schedule_ids():
    from uuid import UUID

    orders, operations, machines = scenario()

    first = create_schedule(orders, operations, machines, START)
    second = create_schedule(orders, operations, machines, START)

    assert first.schedule_id != second.schedule_id
    assert first.schedule_id.startswith("SCHEDULE-OPT-")
    UUID(first.schedule_id.removeprefix("SCHEDULE-OPT-"))
    UUID(second.schedule_id.removeprefix("SCHEDULE-OPT-"))


def test_schedule_handles_model_invalid_and_unknown_status(monkeypatch):
    from ortools.sat.python import cp_model

    orders, operations, machines = scenario()

    class FakeModelInvalidSolver:
        def __init__(self):
            self.parameters = type("Params", (), {"max_time_in_seconds": 0.0})()

        def Solve(self, _model):
            return cp_model.MODEL_INVALID

        def StatusName(self, _status):
            return "MODEL_INVALID"

    monkeypatch.setattr(cp_model, "CpSolver", FakeModelInvalidSolver)
    with pytest.raises(ScheduleSolverError) as exc_info:
        create_schedule(orders, operations, machines, START)
    assert exc_info.value.status == "MODEL_INVALID"
    assert not isinstance(exc_info.value, ScheduleSolverLimitError)

    class FakeUnknownSolver(FakeModelInvalidSolver):
        def Solve(self, _model):
            return cp_model.UNKNOWN

        def StatusName(self, _status):
            return "UNKNOWN"

    monkeypatch.setattr(cp_model, "CpSolver", FakeUnknownSolver)
    with pytest.raises(ScheduleSolverLimitError) as limit_info:
        create_schedule(orders, operations, machines, START)
    assert limit_info.value.status == "UNKNOWN"


def test_schedule_accepts_feasible_status_and_checks_post_validation(monkeypatch):
    from ortools.sat.python import cp_model

    orders, operations, machines = scenario()
    real_solver_cls = cp_model.CpSolver

    class FeasibleStatusSolver(real_solver_cls):
        def Solve(self, model):
            status = super().Solve(model)
            return cp_model.FEASIBLE if status == cp_model.OPTIMAL else status

    monkeypatch.setattr(cp_model, "CpSolver", FeasibleStatusSolver)
    schedule = create_schedule(orders, operations, machines, START)
    assert len(schedule.assignments) == 3
