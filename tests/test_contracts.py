from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from shared.enums import (
    ActionType,
    AgentType,
    DecisionStatus,
    MachineStatus,
    MessageType,
    Severity,
)
from shared.schemas import (
    AgentMessage,
    AnomalyAlert,
    Decision,
    Machine,
    NegotiationRequest,
    ProductionOrder,
    Proposal,
    ProposedAction,
    ScheduleAssignment,
    SensorReading,
)


def create_reading():
    return SensorReading(
        machine_id="M2",
        temperature=95.5,
        vibration=8.2,
        pressure=5.4,
        rpm=1500,
        current=12.5,
        torque=42.0,
    )


def create_alert():
    return AnomalyAlert(
        machine_id="M2",
        severity=Severity.CRITICAL,
        confidence=0.96,
        description="Critical anomaly detected.",
        sensor_reading=create_reading(),
        model_version="v1",
    )


def test_valid_sensor_reading():
    reading = create_reading()

    assert reading.machine_id == "M2"
    assert reading.temperature == 95.5


def test_invalid_vibration():
    with pytest.raises(ValidationError):
        SensorReading(
            machine_id="M2",
            vibration=-5,
        )


def test_valid_machine():
    machine = Machine(
        machine_id="M2",
        name="Machine 2",
        station="machining",
        capacity=100,
        compatible_operations=["machining"],
    )

    assert machine.status == MachineStatus.AVAILABLE
    assert machine.speed_factor == 1.0


def test_invalid_machine_workload():
    with pytest.raises(ValidationError):
        Machine(
            machine_id="M2",
            name="Machine 2",
            station="machining",
            capacity=100,
            workload=150,
        )


def test_invalid_order_quantity():
    with pytest.raises(ValidationError):
        ProductionOrder(
            order_id="ORD-001",
            product_type="product_a",
            quantity=0,
            deadline=datetime.now(timezone.utc),
        )


def test_invalid_schedule_times():
    now = datetime.now(timezone.utc)

    with pytest.raises(ValidationError):
        ScheduleAssignment(
            operation_id="OP-001",
            order_id="ORD-001",
            machine_id="M2",
            start_time=now,
            end_time=now - timedelta(minutes=10),
        )


def test_valid_anomaly_alert():
    alert = create_alert()

    assert alert.severity == Severity.CRITICAL
    assert alert.confidence == 0.96
    assert alert.alert_id


def test_invalid_alert_confidence():
    with pytest.raises(ValidationError):
        AnomalyAlert(
            machine_id="M2",
            severity=Severity.CRITICAL,
            confidence=1.5,
            description="Invalid confidence.",
            sensor_reading=create_reading(),
            model_version="v1",
        )


def test_negotiation_request():
    alert = create_alert()

    request = NegotiationRequest(
        alert_id=alert.alert_id,
        machine_id=alert.machine_id,
        recipient=AgentType.PLANNING,
        objective="Minimize production delays.",
    )

    assert request.sender == AgentType.COORDINATOR
    assert request.round_number == 1
    assert request.negotiation_id


def test_proposal():
    proposal = Proposal(
        request_id="REQ-001",
        negotiation_id="NEG-001",
        agent=AgentType.PLANNING,
        actions=[
            ProposedAction(
                action_type=ActionType.REALLOCATE,
                machine_id="M2",
                target_machine_id="M4",
                operation_ids=["OP-001"],
            )
        ],
        explanation="Reallocate operation to M4.",
        estimated_delay_minutes=15,
        feasible=True,
    )

    assert proposal.feasible is True
    assert proposal.estimated_delay_minutes == 15


def test_pending_decision():
    decision = Decision(
        alert_id="ALERT-001",
        actions=[ProposedAction(action_type=ActionType.RESCHEDULE)],
        explanation="Reschedule affected operations.",
    )

    assert decision.status == DecisionStatus.PENDING
    assert decision.requires_human_approval is True


def test_decision_without_required_approval():
    with pytest.raises(ValidationError):
        Decision(
            alert_id="ALERT-001",
            actions=[ProposedAction(action_type=ActionType.RESCHEDULE)],
            explanation="Reschedule production.",
            requires_human_approval=True,
            status=DecisionStatus.APPROVED,
        )


def test_agent_message():
    alert = create_alert()

    message = AgentMessage(
        sender=AgentType.SUPERVISION,
        recipient=AgentType.COORDINATOR,
        message_type=MessageType.ALERT,
        payload=alert.model_dump(mode="json"),
    )

    restored_alert = AnomalyAlert.model_validate(message.payload)

    assert restored_alert.machine_id == "M2"
    assert restored_alert.severity == Severity.CRITICAL
