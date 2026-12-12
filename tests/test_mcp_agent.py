import asyncio
from unittest.mock import Mock

from langchain_core.messages import AIMessage, ToolMessage

from agents.coordinator.mcp_agent import MCPCoordinatorAgent
from agents.coordinator.schemas import CoordinatorAnalysis
from shared.enums import ActionType, Severity
from shared.schemas import AnomalyAlert, SensorReading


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


def create_mock_client():

    client = Mock()

    tool = Mock()
    tool.name = "get_machine_status"
    tool.description = "Retrieve machine status."
    tool.inputSchema = {
        "type": "object",
        "properties": {"machine_id": {"type": "string"}},
        "required": ["machine_id"],
    }

    client.list_tools_sync.return_value = [tool]

    result = Mock()

    result.model_dump_json.return_value = '{"machine_id":"M2","severity":"critical"}'

    client.call_tool_sync.return_value = result

    return client


def create_mock_llm():

    llm = Mock()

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

    llm.with_structured_output.return_value.invoke.return_value = CoordinatorAnalysis(
        summary="Critical condition.",
        recommended_action=ActionType.STOP_MACHINE,
        consult_planning=True,
        consult_resources=True,
        explanation="Protective action recommended.",
    )

    return llm


def test_mcp_tool_discovery():

    client = create_mock_client()

    agent = MCPCoordinatorAgent(
        mcp_client=client,
        llm=create_mock_llm(),
    )

    tools = asyncio.run(agent.adiscover_tools())

    assert len(tools) == 1
    assert tools[0]["name"] == "get_machine_status"


def test_mcp_tool_execution():

    client = create_mock_client()
    llm = create_mock_llm()

    agent = MCPCoordinatorAgent(
        mcp_client=client,
        llm=llm,
    )

    decision = agent.handle_alert(create_alert())

    client.call_tool_sync.assert_called_once_with(
        "get_machine_status",
        {"machine_id": "M2"},
    )

    assert decision.actions[0].action_type == (ActionType.STOP_MACHINE)

    messages = llm.with_structured_output.return_value.invoke.call_args.args[0]

    assert any(isinstance(message, ToolMessage) for message in messages)


def test_mcp_connection_failure():

    client = Mock()

    client.list_tools_sync.side_effect = ConnectionError("MCP server unavailable")

    agent = MCPCoordinatorAgent(
        mcp_client=client,
        llm=create_mock_llm(),
    )

    decision = agent.handle_alert(create_alert())

    assert decision.actions[0].action_type == (ActionType.STOP_MACHINE)

    assert "fallback applied" in decision.explanation


def test_unauthorized_tool():

    client = create_mock_client()

    agent = MCPCoordinatorAgent(
        mcp_client=client,
        llm=create_mock_llm(),
    )

    result = asyncio.run(
        agent._execute_mcp_tool(
            {
                "name": "delete_machine",
                "args": {"machine_id": "M2"},
                "id": "call-002",
            }
        )
    )

    assert "MCP tool execution failed" in result.content

    client.call_tool_sync.assert_not_called()
