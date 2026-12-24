import asyncio
from threading import Event
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from agents.coordinator.async_compat import BlockingCallAdapter
from agents.coordinator.llm_agent import LLMCoordinatorAgent
from agents.coordinator.mcp_agent import MCPCoordinatorAgent
from agents.coordinator.schemas import CoordinatorAnalysis
from agents.coordinator.tool_agent import ToolCoordinatorAgent
from integrations.mcp.client import IndustrialMCPClient
from integrations.mcp.demo_context import create_demo_context
from shared.enums import ActionType, Severity
from shared.schemas import AnomalyAlert, SensorReading


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def alert():
    return AnomalyAlert(
        machine_id="M2",
        severity=Severity.CRITICAL,
        confidence=0.96,
        description="Simulated critical condition.",
        sensor_reading=SensorReading(machine_id="M2", temperature=98.0),
        model_version="test-v1",
    )


@pytest.fixture
def analysis():
    return CoordinatorAnalysis(
        summary="Critical condition.",
        recommended_action=ActionType.STOP_MACHINE,
        consult_planning=True,
        consult_resources=True,
        explanation="Review a protective action.",
    )


@pytest.fixture
def llm(analysis):
    model = Mock()
    model.with_structured_output.return_value.ainvoke = AsyncMock(return_value=analysis)
    model.bind_tools.return_value.ainvoke = AsyncMock(
        side_effect=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "get_machine_status",
                        "args": {"machine_id": "M2"},
                        "id": "machine-status",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="Machine status received."),
        ],
    )
    model.aclose = AsyncMock()
    return model


@pytest.mark.anyio
async def test_normal_skips_async_gemini_and_mcp(llm, alert):
    client = Mock(spec=IndustrialMCPClient)
    agent = MCPCoordinatorAgent(llm=llm, mcp_client=client)
    normal_alert = alert.model_copy(update={"severity": Severity.NORMAL})

    decision = await agent.ahandle_alert(normal_alert)

    assert decision.actions[0].action_type == ActionType.CONTINUE_PRODUCTION
    assert decision.requires_human_approval is False
    client.list_tools.assert_not_called()
    llm.with_structured_output.return_value.ainvoke.assert_not_called()


@pytest.mark.anyio
async def test_async_local_tools_use_the_async_model(llm, alert):
    agent = ToolCoordinatorAgent(context=create_demo_context(), llm=llm)

    decision = await agent.ahandle_alert(alert)

    assert decision.alert_id == alert.alert_id
    assert decision.requires_human_approval
    assert "Unverified LLM advisory" in decision.explanation
    draft = llm.bind_tools.return_value
    structured = llm.with_structured_output.return_value
    draft.invoke.assert_not_called()
    structured.invoke.assert_not_called()
    assert draft.ainvoke.await_count == 2
    messages = structured.ainvoke.await_args.args[0]
    tool_message = next(
        message for message in messages if isinstance(message, ToolMessage)
    )
    assert tool_message.tool_call_id == "machine-status"
    assert "critical" in tool_message.content


@pytest.mark.anyio
async def test_async_coordinator_calls_a_real_stdio_server(llm, alert):
    agent = MCPCoordinatorAgent(llm=llm, analysis_timeout=20)

    decision = await agent.ahandle_alert(alert)

    assert "Unverified LLM advisory" in decision.explanation
    structured = llm.with_structured_output.return_value
    messages = structured.ainvoke.await_args.args[0]
    tool_message = next(
        message for message in messages if isinstance(message, ToolMessage)
    )
    assert tool_message.tool_call_id == "machine-status"
    assert "critical" in tool_message.content


@pytest.mark.anyio
async def test_timeout_cancels_mcp_discovery_and_uses_policy(llm, alert):
    client = Mock(spec=IndustrialMCPClient)
    started = asyncio.Event()
    cleaned_up = asyncio.Event()

    async def slow_discovery():
        started.set()
        try:
            await asyncio.Future()
        finally:
            cleaned_up.set()

    client.list_tools.side_effect = slow_discovery
    agent = MCPCoordinatorAgent(llm=llm, mcp_client=client, analysis_timeout=0.05)

    decision = await agent.ahandle_alert(alert)

    assert started.is_set()
    assert cleaned_up.is_set()
    assert decision.actions[0].action_type == ActionType.STOP_MACHINE
    assert "fallback applied" in decision.explanation
    client.list_tools_sync.assert_not_called()
    llm.bind_tools.assert_not_called()


@pytest.mark.anyio
async def test_caller_cancellation_propagates_and_releases_slot(llm, alert, analysis):
    started = asyncio.Event()
    cleaned_up = asyncio.Event()
    structured = llm.with_structured_output.return_value.ainvoke

    async def slow_model(messages):
        started.set()
        try:
            await asyncio.Future()
        finally:
            cleaned_up.set()

    structured.side_effect = slow_model
    agent = LLMCoordinatorAgent(llm=llm, max_concurrent_analyses=1)

    async with asyncio.timeout(2):
        task = asyncio.create_task(agent.ahandle_alert(alert))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert cleaned_up.is_set()

        structured.side_effect = None
        assert await agent.aanalyze_alert(alert) == analysis


@pytest.mark.anyio
async def test_wait_for_analysis_slot_counts_toward_timeout(llm, alert, analysis):
    entered = asyncio.Event()
    release = asyncio.Event()
    structured = llm.with_structured_output.return_value.ainvoke

    async def slow_model(messages):
        entered.set()
        await release.wait()
        return analysis

    structured.side_effect = slow_model
    agent = LLMCoordinatorAgent(llm=llm, max_concurrent_analyses=1)

    async with asyncio.timeout(2), asyncio.TaskGroup() as tasks:
        first = tasks.create_task(agent.aanalyze_alert(alert))
        await entered.wait()
        try:
            agent.analysis_timeout = 0.05
            with pytest.raises(TimeoutError):
                await agent.aanalyze_alert(alert)
            structured.assert_awaited_once()
        finally:
            release.set()

    assert first.result() == analysis


@pytest.mark.anyio
async def test_cancelled_blocking_call_keeps_its_slot_until_thread_finishes():
    adapter = BlockingCallAdapter()
    loop = asyncio.get_running_loop()
    entered = asyncio.Event()
    release = Event()
    second_operation = Mock(return_value="done")

    def blocking_operation():
        loop.call_soon_threadsafe(entered.set)
        release.wait(timeout=5)

    async with asyncio.timeout(2):
        try:
            first = asyncio.create_task(adapter.call(blocking_operation))
            await entered.wait()
            first.cancel()
            with pytest.raises(asyncio.CancelledError):
                await first

            with pytest.raises(TimeoutError):
                async with asyncio.timeout(0.05):
                    await adapter.call(second_operation)
            second_operation.assert_not_called()
        finally:
            release.set()

        assert await adapter.call(second_operation) == "done"


@pytest.mark.anyio
async def test_sync_entry_rejects_a_running_loop(llm, alert):
    agent = LLMCoordinatorAgent(llm=llm)

    with pytest.raises(RuntimeError, match="async API"):
        agent.handle_alert(alert)


@pytest.mark.anyio
async def test_async_context_closes_only_the_owned_model(monkeypatch, llm, alert):
    monkeypatch.setattr("agents.coordinator.llm_agent.create_llm", lambda: llm)

    async with LLMCoordinatorAgent(llm=llm) as injected_agent:
        await injected_agent.ahandle_alert(alert)
    llm.aclose.assert_not_called()

    async with LLMCoordinatorAgent() as owned_agent:
        await owned_agent.ahandle_alert(alert)
    llm.aclose.assert_awaited_once()
