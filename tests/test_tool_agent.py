from unittest.mock import Mock

from langchain_core.messages import AIMessage, ToolMessage

from agents.coordinator.industrial_context import IndustrialContext
from agents.coordinator.schemas import CoordinatorAnalysis
from agents.coordinator.tool_agent import ToolCoordinatorAgent
from shared.enums import ActionType, Severity
from shared.schemas import (
    AnomalyAlert,
    Machine,
    ProductionSchedule,
    SensorReading,
)


def create_context():

    return IndustrialContext(
        machines=[
            Machine(
                machine_id="M2",
                name="Machine 2",
                station="machining",
                capacity=100,
                severity=Severity.CRITICAL,
            )
        ],
        sensor_readings=[],
        current_schedule=ProductionSchedule(schedule_id="SCH-001"),
    )


def create_alert():

    return AnomalyAlert(
        machine_id="M2",
        severity=Severity.CRITICAL,
        confidence=0.96,
        description="Critical anomaly.",
        sensor_reading=SensorReading(
            machine_id="M2",
            temperature=98.0,
        ),
        model_version="test-v1",
    )


def create_mock_llm():

    llm = Mock()

    llm.with_structured_output.return_value.invoke.return_value = CoordinatorAnalysis(
        summary="Critical machine condition.",
        recommended_action=ActionType.STOP_MACHINE,
        consult_planning=True,
        consult_resources=True,
        missing_information=[],
        explanation="Protective action recommended.",
    )

    return llm


def test_tool_call_execution():

    llm = create_mock_llm()

    llm.bind_tools.return_value.invoke.side_effect = [
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "get_machine_status",
                    "args": {"machine_id": "M2"},
                    "id": "call-001",
                    "type": "tool_call",
                }
            ],
        ),
        AIMessage(content="Machine status retrieved."),
    ]

    agent = ToolCoordinatorAgent(
        context=create_context(),
        llm=llm,
    )

    decision = agent.handle_alert(create_alert())

    assert decision.actions[0].action_type == (ActionType.STOP_MACHINE)

    assert llm.bind_tools.return_value.invoke.call_count == 2

    messages = llm.with_structured_output.return_value.invoke.call_args.args[0]

    tool_messages = [
        message for message in messages if isinstance(message, ToolMessage)
    ]

    assert len(tool_messages) == 1
    assert tool_messages[0].tool_call_id == "call-001"
    assert "critical" in tool_messages[0].content


def test_unknown_tool():

    agent = ToolCoordinatorAgent(
        context=create_context(),
        llm=create_mock_llm(),
    )

    result = agent._execute_tool(
        {
            "name": "unknown_tool",
            "args": {},
            "id": "call-002",
        }
    )

    assert "Unknown tool" in result.content


def test_invalid_tool_arguments():

    agent = ToolCoordinatorAgent(
        context=create_context(),
        llm=create_mock_llm(),
    )

    result = agent._execute_tool(
        {
            "name": "get_machine_status",
            "args": {},
            "id": "call-003",
        }
    )

    assert "Tool execution failed" in result.content


def test_tool_round_limit():

    llm = create_mock_llm()

    llm.bind_tools.return_value.invoke.return_value = AIMessage(
        content="",
        tool_calls=[
            {
                "name": "get_current_schedule",
                "args": {},
                "id": "call-004",
                "type": "tool_call",
            }
        ],
    )

    agent = ToolCoordinatorAgent(
        context=create_context(),
        llm=llm,
        max_tool_rounds=2,
    )

    agent.analyze_alert(create_alert())

    assert llm.bind_tools.return_value.invoke.call_count == 2
