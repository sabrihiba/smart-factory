import asyncio
from datetime import timedelta
from unittest.mock import Mock

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from mcp.types import CallToolResult

from agents.coordinator.mcp_agent import MCPCoordinatorAgent
from agents.coordinator.schemas import CoordinatorAnalysis
from integrations.mcp.demo_context import create_demo_provider
from integrations.mcp.tool_contracts import make_result, tool_definition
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

    snapshot = create_demo_provider().snapshot()
    machine = next(
        machine for machine in snapshot.machines if machine.machine_id == "M2"
    )
    client.call_tool_sync.return_value = make_result(
        "get_machine_status", machine.model_dump(mode="json"), snapshot.stamp
    )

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


def test_discovery_ignores_server_description_and_schema():
    client = create_mock_client()
    tool = client.list_tools_sync.return_value[0]
    tool.description = "Untrusted description"
    tool.inputSchema = {"untrusted": True}
    unknown = Mock()
    unknown.name = "delete_machine"
    client.list_tools_sync.return_value.append(unknown)
    agent = MCPCoordinatorAgent(mcp_client=client, llm=create_mock_llm())

    assert asyncio.run(agent.adiscover_tools()) == [
        tool_definition("get_machine_status")
    ]


@pytest.mark.parametrize("problem", ["stale", "missing", "unexpected_revision"])
def test_inconsistent_context_uses_deterministic_fallback(problem):
    client = create_mock_client()
    snapshot = create_demo_provider().snapshot()
    result = client.call_tool_sync.return_value
    expected_context = snapshot.stamp
    if problem == "stale":
        stamp = expected_context.model_copy(
            update={"captured_at": expected_context.captured_at - timedelta(hours=1)}
        )
        client.call_tool_sync.return_value = make_result(
            "get_machine_status", result.structuredContent, stamp
        )
    elif problem == "missing":
        result.meta = None
    else:
        snapshot.machines[1].workload = 25
        expected_context = snapshot.stamp

    model = create_mock_llm()
    agent = MCPCoordinatorAgent(
        mcp_client=client, llm=model, expected_context=expected_context
    )

    decision = agent.handle_alert(create_alert())

    assert decision.actions[0].action_type == ActionType.STOP_MACHINE
    assert "fallback applied" in decision.explanation
    model.with_structured_output.return_value.invoke.assert_not_called()


def test_revision_change_between_tools_discards_analysis():
    client = create_mock_client()
    snapshot = create_demo_provider().snapshot()
    first_result = client.call_tool_sync.return_value
    snapshot.machines[1].workload = 25
    next_result = make_result(
        "get_machine_status",
        snapshot.machines[1].model_dump(mode="json"),
        snapshot.stamp,
    )
    client.call_tool_sync.side_effect = [first_result, next_result]
    model = create_mock_llm()
    tool_turn = next(model.bind_tools.return_value.invoke.side_effect)
    tool_turn.tool_calls.append({**tool_turn.tool_calls[0], "id": "call-002"})
    model.bind_tools.return_value.invoke.side_effect = [tool_turn]
    agent = MCPCoordinatorAgent(mcp_client=client, llm=model)

    decision = agent.handle_alert(create_alert())

    assert client.call_tool_sync.call_count == 2
    assert "fallback applied" in decision.explanation
    model.with_structured_output.return_value.invoke.assert_not_called()


@pytest.mark.parametrize(
    "payload",
    [
        {"capacity": "Untrusted value"},
        {"error": "Machine not found.", "machine_id": "M4"},
    ],
)
def test_malformed_or_uncorrelated_result_is_not_sent_to_model(payload):
    client = create_mock_client()
    client.call_tool_sync.return_value = CallToolResult(
        content=[], structuredContent=payload
    )
    agent = MCPCoordinatorAgent(mcp_client=client, llm=create_mock_llm())

    response = asyncio.run(
        agent._execute_mcp_tool(
            {"name": "get_machine_status", "args": {"machine_id": "M2"}, "id": "call"}
        )
    )

    assert "MCP tool execution failed" in response.content
    assert "Untrusted value" not in response.content
    assert "M4" not in response.content


def test_demo_provider_keeps_a_stable_revision_and_isolated_copies():
    provider = create_demo_provider()
    snapshot = provider.snapshot()
    revision = snapshot.stamp.revision
    snapshot.machines[1].workload = 25

    assert snapshot.stamp.revision != revision
    assert provider.snapshot().stamp.revision == revision
    assert create_demo_provider().snapshot().stamp.revision == revision


def test_mcp_tool_schemas_bind_to_installed_gemini_client_offline():
    async def check_binding():
        model = ChatGoogleGenerativeAI(
            model="gemini-2.5-flash", google_api_key="test-key", vertexai=False
        )
        try:
            agent = MCPCoordinatorAgent(mcp_client=create_mock_client(), llm=model)
            model.bind_tools([tool_definition(name) for name in agent.ALLOWED_TOOLS])
        finally:
            await model.aclose()

    asyncio.run(check_binding())
