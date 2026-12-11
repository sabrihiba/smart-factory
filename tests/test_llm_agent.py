from unittest.mock import Mock

from agents.coordinator.llm_agent import LLMCoordinatorAgent
from agents.coordinator.schemas import CoordinatorAnalysis
from shared.enums import ActionType, DecisionStatus, Severity
from shared.schemas import AnomalyAlert, SensorReading


def create_alert(severity: Severity) -> AnomalyAlert:
    return AnomalyAlert(
        machine_id="M2",
        severity=severity,
        confidence=0.96,
        description="Simulated industrial anomaly.",
        sensor_reading=SensorReading(
            machine_id="M2",
            temperature=95.5,
            vibration=8.2,
        ),
        model_version="test-v1",
    )


def create_mock_llm(action: ActionType):
    llm = Mock()

    structured_llm = llm.with_structured_output.return_value

    structured_llm.invoke.return_value = CoordinatorAnalysis(
        summary="Abnormal machine condition.",
        recommended_action=action,
        consult_planning=True,
        consult_resources=True,
        missing_information=[],
        explanation="Production adaptation recommended.",
    )

    return llm


def test_normal_without_llm_call():
    llm = create_mock_llm(ActionType.CONTINUE_PRODUCTION)

    agent = LLMCoordinatorAgent(llm=llm)

    decision = agent.handle_alert(create_alert(Severity.NORMAL))

    assert decision.actions[0].action_type == (ActionType.CONTINUE_PRODUCTION)

    llm.with_structured_output.return_value.invoke.assert_not_called()


def test_structured_analysis():
    llm = create_mock_llm(ActionType.REDUCE_SPEED)

    agent = LLMCoordinatorAgent(llm=llm)

    analysis = agent.analyze_alert(create_alert(Severity.WARNING))

    assert isinstance(analysis, CoordinatorAnalysis)
    assert analysis.consult_planning is True
    assert analysis.consult_resources is True


def test_warning_with_llm():
    llm = create_mock_llm(ActionType.REDUCE_SPEED)

    agent = LLMCoordinatorAgent(llm=llm)

    decision = agent.handle_alert(create_alert(Severity.WARNING))

    assert decision.actions[0].action_type == (ActionType.REDUCE_SPEED)

    assert decision.requires_human_approval is True
    assert "Unverified LLM advisory" in decision.explanation


def test_unsafe_recommendation_rejected():
    llm = create_mock_llm(ActionType.CONTINUE_PRODUCTION)

    agent = LLMCoordinatorAgent(llm=llm)

    decision = agent.handle_alert(create_alert(Severity.CRITICAL))

    actions = [action.action_type for action in decision.actions]

    assert ActionType.STOP_MACHINE in actions
    assert ActionType.CONTINUE_PRODUCTION not in actions
    assert "recommendation rejected" in decision.explanation


def test_llm_failure_fallback():
    llm = Mock()

    llm.with_structured_output.return_value.invoke.side_effect = TimeoutError(
        "Simulated timeout"
    )

    agent = LLMCoordinatorAgent(llm=llm)

    decision = agent.handle_alert(create_alert(Severity.CRITICAL))

    actions = [action.action_type for action in decision.actions]

    assert ActionType.STOP_MACHINE in actions
    assert "fallback applied" in decision.explanation


def test_invalid_llm_response_fallback():
    llm = Mock()

    llm.with_structured_output.return_value.invoke.return_value = {
        "invalid_field": "invalid response"
    }

    agent = LLMCoordinatorAgent(llm=llm)

    decision = agent.handle_alert(create_alert(Severity.WARNING))

    assert decision.actions[0].action_type == (ActionType.REDUCE_SPEED)

    assert "fallback applied" in decision.explanation


def test_decision_traceability():
    llm = create_mock_llm(ActionType.STOP_MACHINE)

    agent = LLMCoordinatorAgent(llm=llm)

    alert = create_alert(Severity.CRITICAL)

    decision = agent.handle_alert(alert)

    assert decision.alert_id == alert.alert_id
    assert decision.status == DecisionStatus.PENDING
    assert decision.requires_human_approval is True
