from datetime import datetime, timedelta, timezone

from agents.planning import PlanningAgent
from agents.resources import ResourceAgent
from shared.enums import ActionType, AgentType, MachineStatus
from shared.schemas import (
    NegotiationRequest,
)
from shared.schemas.machines import Machine
from shared.schemas.production import (
    ProductionOperation,
    ProductionOrder,
    ProductionSchedule,
    ScheduleAssignment,
)

START = datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)


def make_context():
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
    ]
    orders = [
        ProductionOrder(
            order_id="C1",
            product_type="A",
            quantity=1,
            deadline=START + timedelta(minutes=60),
        )
    ]
    operations = [
        ProductionOperation(
            operation_id="O1",
            order_id="C1",
            operation_type="assembly",
            sequence=1,
            duration_minutes=20,
            compatible_machine_ids=["M1"],
        ),
        ProductionOperation(
            operation_id="O2",
            order_id="C1",
            operation_type="testing",
            sequence=2,
            duration_minutes=10,
            compatible_machine_ids=["M2"],
        ),
    ]
    schedule = ProductionSchedule(
        schedule_id="S1",
        assignments=[
            ScheduleAssignment(
                operation_id="O1",
                order_id="C1",
                machine_id="M1",
                start_time=START,
                end_time=START + timedelta(minutes=20),
            ),
            ScheduleAssignment(
                operation_id="O2",
                order_id="C1",
                machine_id="M2",
                start_time=START + timedelta(minutes=20),
                end_time=START + timedelta(minutes=30),
            ),
        ],
    )
    return machines, orders, operations, schedule


def make_request(machine_id="M2"):
    return NegotiationRequest(
        alert_id="A1",
        machine_id=machine_id,
        recipient=AgentType.PLANNING,
        objective="Optimiser le planning.",
        timestamp=START,
    )


def test_planning_agent_returns_valid_feasible_proposal():
    machines, orders, operations, current = make_context()

    proposal = PlanningAgent().propose(
        make_request(),
        orders,
        operations,
        machines,
        current,
    )

    assert proposal.agent == AgentType.PLANNING
    assert proposal.feasible is True
    assert proposal.proposed_schedule is not None
    assert proposal.actions[0].action_type == ActionType.RESCHEDULE


def test_planning_agent_returns_infeasible_proposal():
    machines, orders, operations, current = make_context()
    for machine in machines:
        machine.status = MachineStatus.UNAVAILABLE

    proposal = PlanningAgent().propose(
        make_request(),
        orders,
        operations,
        machines,
        current,
    )

    assert proposal.feasible is False
    assert proposal.proposed_schedule is None
    assert proposal.constraints_violated


def test_resource_agent_proposes_reallocation():
    machines, _, operations, current = make_context()
    machines[1].status = MachineStatus.UNAVAILABLE
    machines.append(
        Machine(
            machine_id="M3",
            name="Test polyvalente",
            station="C",
            compatible_operations=["testing"],
            capacity=100,
        )
    )
    for operation in operations:
        if operation.operation_id == "O2":
            operation.compatible_machine_ids = ["M2", "M3"]

    request = make_request()
    proposal = ResourceAgent().propose(
        request,
        machines,
        operations,
        current,
    )

    assert proposal.feasible is True
    assert proposal.actions[0].target_machine_id == "M3"
    assert ResourceAgent().validate_proposal(
        proposal,
        machines,
        operations,
        current,
    )


def test_resource_agent_returns_impossibility_for_unknown_machine():
    machines, _, operations, current = make_context()

    proposal = ResourceAgent().propose(
        make_request("M999"),
        machines,
        operations,
        current,
    )

    assert proposal.feasible is False
    assert proposal.constraints_violated


def test_resource_agent_validates_planning_agent_proposal():
    machines, orders, operations, current = make_context()

    proposal = PlanningAgent().propose(
        make_request(),
        orders,
        operations,
        machines,
        current,
    )

    assert proposal.agent == AgentType.PLANNING
    assert proposal.feasible is True
    assert ResourceAgent().validate_proposal(
        proposal,
        machines,
        operations,
        current,
    )


def test_resource_agent_rejects_infeasible_or_empty_schedule_proposal():
    machines, orders, operations, current = make_context()
    request = make_request()

    infeasible = PlanningAgent().propose(
        request,
        orders,
        operations,
        [m.model_copy(update={"status": MachineStatus.UNAVAILABLE}) for m in machines],
        current,
    )
    assert infeasible.feasible is False
    assert not ResourceAgent().validate_proposal(
        infeasible,
        machines,
        operations,
        current,
    )


def test_resource_agent_rejects_proposal_from_other_agent():
    machines, orders, operations, current = make_context()

    proposal = PlanningAgent().propose(
        make_request(),
        orders,
        operations,
        machines,
        current,
    ).model_copy(update={"agent": AgentType.SUPERVISION})

    assert not ResourceAgent().validate_proposal(
        proposal,
        machines,
        operations,
        current,
    )


def test_resource_agent_rejects_feasible_proposal_without_schedule():
    machines, orders, operations, current = make_context()

    proposal = PlanningAgent().propose(
        make_request(),
        orders,
        operations,
        machines,
        current,
    ).model_copy(update={"proposed_schedule": None, "feasible": True})

    assert proposal.feasible is True
    assert proposal.proposed_schedule is None
    assert not ResourceAgent().validate_proposal(
        proposal,
        machines,
        operations,
        current,
    )
