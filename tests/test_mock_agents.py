from datetime import datetime, timedelta, timezone

import pytest

from agents.mocks import (
    MockPlanningAgent,
    MockResourceAgent,
    MockSupervisionAgent,
)
from shared.enums import (
    ActionType,
    AgentType,
    MachineStatus,
    Severity,
)
from shared.schemas import (
    Machine,
    NegotiationRequest,
    ProductionOperation,
    ProductionSchedule,
    ScheduleAssignment,
    SensorReading,
)


@pytest.fixture
def production_context():

    now = datetime.now(timezone.utc)

    machines = [
        Machine(
            machine_id="M2",
            name="Machine 2",
            station="machining",
            capacity=120,
            status=MachineStatus.UNAVAILABLE,
            severity=Severity.CRITICAL,
            compatible_operations=["machining"],
        ),
        Machine(
            machine_id="M3",
            name="Machine 3",
            station="machining",
            capacity=110,
            status=MachineStatus.AVAILABLE,
            severity=Severity.NORMAL,
            compatible_operations=["machining"],
        ),
        Machine(
            machine_id="M4",
            name="Machine 4",
            station="machining",
            capacity=140,
            status=MachineStatus.AVAILABLE,
            severity=Severity.NORMAL,
            compatible_operations=["machining"],
        ),
    ]

    operations = [
        ProductionOperation(
            operation_id="OP-001",
            order_id="ORD-001",
            operation_type="machining",
            sequence=1,
            duration_minutes=60,
            compatible_machine_ids=["M2", "M3", "M4"],
        )
    ]

    schedule = ProductionSchedule(
        schedule_id="SCH-001",
        assignments=[
            ScheduleAssignment(
                operation_id="OP-001",
                order_id="ORD-001",
                machine_id="M2",
                start_time=now,
                end_time=now + timedelta(minutes=60),
            )
        ],
    )

    request = NegotiationRequest(
        alert_id="ALERT-001",
        machine_id="M2",
        recipient=AgentType.PLANNING,
        objective="Find alternative machines.",
    )

    return machines, operations, schedule, request


@pytest.mark.parametrize(
    "severity",
    [
        Severity.NORMAL,
        Severity.WARNING,
        Severity.CRITICAL,
    ],
)
def test_supervision_classification(severity):

    agent = MockSupervisionAgent(severity=severity)

    alert = agent.analyze(SensorReading(machine_id="M2"))

    assert alert.severity == severity
    assert alert.machine_id == "M2"
    assert alert.model_version == "mock-v1"


def test_planning_proposal(production_context):

    machines, operations, schedule, request = production_context

    agent = MockPlanningAgent()

    proposal = agent.propose(
        request,
        [],
        operations,
        machines,
        schedule,
    )

    assert proposal.feasible is True

    assert proposal.actions[0].action_type == (ActionType.REALLOCATE)

    assert proposal.actions[0].target_machine_id == "M3"


def test_resource_proposal(production_context):

    machines, operations, schedule, request = production_context

    agent = MockResourceAgent()

    proposal = agent.propose(
        request,
        machines,
        operations,
        schedule,
    )

    assert proposal.feasible is True
    assert proposal.actions[0].target_machine_id == "M4"


def test_no_available_machine(production_context):

    machines, operations, schedule, request = production_context

    agent = MockPlanningAgent()

    proposal = agent.propose(
        request,
        [],
        operations,
        [machines[0]],
        schedule,
    )

    assert proposal.feasible is False
    assert proposal.actions == []


def test_valid_proposal(production_context):

    machines, operations, schedule, request = production_context

    planning = MockPlanningAgent()
    resources = MockResourceAgent()

    proposal = planning.propose(
        request,
        [],
        operations,
        machines,
        schedule,
    )

    assert (
        resources.validate_proposal(
            proposal,
            machines,
            operations,
            schedule,
        )
        is True
    )


def test_unavailable_target_rejected(production_context):

    machines, operations, schedule, request = production_context

    planning = MockPlanningAgent()
    resources = MockResourceAgent()

    proposal = planning.propose(
        request,
        [],
        operations,
        machines,
        schedule,
    )

    machines[1].status = MachineStatus.UNAVAILABLE

    assert (
        resources.validate_proposal(
            proposal,
            machines,
            operations,
            schedule,
        )
        is False
    )


def test_incompatible_target_rejected(production_context):

    machines, operations, schedule, request = production_context

    planning = MockPlanningAgent()
    resources = MockResourceAgent()

    proposal = planning.propose(
        request,
        [],
        operations,
        machines,
        schedule,
    )

    machines[1].compatible_operations = ["assembly"]

    assert (
        resources.validate_proposal(
            proposal,
            machines,
            operations,
            schedule,
        )
        is False
    )


def test_proposal_traceability(production_context):

    machines, operations, schedule, request = production_context

    agent = MockPlanningAgent()

    proposal = agent.propose(
        request,
        [],
        operations,
        machines,
        schedule,
    )

    assert proposal.request_id == request.request_id

    assert proposal.negotiation_id == request.negotiation_id

    assert proposal.round_number == request.round_number
