from agents.coordinator.reactive_agent import ReactiveCoordinatorAgent
from shared.enums import ActionType, DecisionStatus, Severity
from shared.schemas import AnomalyAlert, SensorReading


def create_alert(severity: Severity) -> AnomalyAlert:
    return AnomalyAlert(
        machine_id="M2",
        severity=severity,
        confidence=0.95,
        description="Test anomaly.",
        sensor_reading=SensorReading(
            machine_id="M2",
            temperature=70.0,
            vibration=3.0,
        ),
        model_version="test-v1",
    )


def test_normal_condition():
    agent = ReactiveCoordinatorAgent()

    decision = agent.handle_alert(create_alert(Severity.NORMAL))

    assert decision.actions[0].action_type == (ActionType.CONTINUE_PRODUCTION)

    assert decision.requires_human_approval is False


def test_warning_condition():
    agent = ReactiveCoordinatorAgent()

    decision = agent.handle_alert(create_alert(Severity.WARNING))

    assert decision.actions[0].action_type == (ActionType.REDUCE_SPEED)

    assert decision.actions[0].speed_factor == 0.7
    assert decision.requires_human_approval is True


def test_critical_condition():
    agent = ReactiveCoordinatorAgent()

    decision = agent.handle_alert(create_alert(Severity.CRITICAL))

    actions = [action.action_type for action in decision.actions]

    assert ActionType.STOP_MACHINE in actions
    assert ActionType.RESCHEDULE in actions
    assert decision.requires_human_approval is True


def test_decision_traceability():
    agent = ReactiveCoordinatorAgent()

    alert = create_alert(Severity.CRITICAL)
    decision = agent.handle_alert(alert)

    assert decision.alert_id == alert.alert_id
    assert decision.status == DecisionStatus.PENDING
