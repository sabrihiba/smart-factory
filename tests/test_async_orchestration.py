import asyncio
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from agents.coordinator.mcp_agent import MCPCoordinatorAgent
from agents.coordinator.reactive_agent import ReactiveCoordinatorAgent
from agents.coordinator.schemas import CoordinatorAnalysis
from agents.mocks import MockPlanningAgent, MockResourceAgent, MockSupervisionAgent
from examples.langgraph_demo import create_initial_state
from integrations.mcp.demo_context import create_demo_provider
from orchestration.graph import create_industrial_graph
from shared.enums import ActionType, AgentType, DecisionStatus, Severity


@pytest.fixture
def anyio_backend():
    return "asyncio"


def make_graph(severity: Severity = Severity.CRITICAL, **overrides):
    agents = {
        "supervision_agent": MockSupervisionAgent(severity),
        "coordinator_agent": ReactiveCoordinatorAgent(),
        "planning_agent": MockPlanningAgent(),
        "resource_agent": MockResourceAgent(),
    }
    return create_industrial_graph(**{**agents, **overrides})


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("severity", "scheduled", "action", "consult"),
    [
        (Severity.NORMAL, True, ActionType.CONTINUE_PRODUCTION, False),
        (Severity.WARNING, False, ActionType.REDUCE_SPEED, False),
        (Severity.WARNING, True, ActionType.REDUCE_SPEED, True),
        (Severity.CRITICAL, True, ActionType.STOP_MACHINE, True),
    ],
)
async def test_async_routing_keeps_protective_policy(
    severity, scheduled, action, consult
):
    planning = Mock(wraps=MockPlanningAgent())
    resources = Mock(wraps=MockResourceAgent())
    state = create_initial_state(severity)
    if not scheduled:
        state["current_schedule"].assignments = []
    graph = make_graph(severity, planning_agent=planning, resource_agent=resources)

    result = await graph.ainvoke(state)

    assert result["consult_specialists"] is consult
    assert planning.propose.called is consult
    assert resources.propose.called is consult
    assert result["decision"].actions[0].action_type == action
    assert result["decision"].status == DecisionStatus.PENDING
    assert result["decision"].alert_id == result["alert"].alert_id
    if consult:
        assert result["decision"].negotiation_id == result["negotiation_id"]
        assert all(
            proposal.negotiation_id == result["negotiation_id"]
            for proposal in result["proposals"]
        )


@pytest.mark.anyio
async def test_async_graph_uses_native_mcp_coordinator_and_real_local_tool():
    snapshot = create_demo_provider().snapshot()
    model = Mock()
    structured = model.with_structured_output.return_value
    structured.ainvoke = AsyncMock(
        return_value=CoordinatorAnalysis(
            summary="Critical condition.",
            recommended_action=ActionType.STOP_MACHINE,
            consult_planning=False,
            consult_resources=False,
            explanation="Confirmed with industrial context.",
        )
    )
    model.bind_tools.return_value.ainvoke = AsyncMock(
        side_effect=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "get_machine_status",
                        "args": {"machine_id": "M2"},
                        "id": "status",
                    }
                ],
            ),
            AIMessage(content="Status received."),
        ]
    )
    async with MCPCoordinatorAgent(
        llm=model, expected_context=snapshot.stamp
    ) as coordinator:
        graph = make_graph(coordinator_agent=coordinator)
        initial_state = create_initial_state(snapshot=snapshot)
        result = await graph.ainvoke(initial_state)

    assert "Confirmed with industrial context." in result["decision"].explanation
    assert result["consult_specialists"] is True
    assert len(result["valid_proposals"]) == 2
    structured.invoke.assert_not_called()
    messages = structured.ainvoke.await_args.args[0]
    tool_message = next(
        message for message in messages if isinstance(message, ToolMessage)
    )
    assert tool_message.tool_call_id == "status"
    assert "critical" in tool_message.content


@pytest.mark.anyio
async def test_supervision_failure_clears_previous_result_and_skips_consultations():
    original = await make_graph().ainvoke(create_initial_state())
    supervision = Mock()
    supervision.analyze = AsyncMock(side_effect=ConnectionError)
    coordinator = Mock()
    coordinator.ahandle_alert = AsyncMock()
    planning, resources = Mock(), Mock()
    graph = make_graph(
        supervision_agent=supervision,
        coordinator_agent=coordinator,
        planning_agent=planning,
        resource_agent=resources,
    )

    result = await graph.ainvoke(original)

    assert result["alert"] is None
    assert result["decision"] is None
    assert result["negotiation_id"] is None
    assert result["proposals"] == result["valid_proposals"] == []
    assert result["issues"] == [
        {"stage": "supervision", "error_type": "ConnectionError"}
    ]
    coordinator.ahandle_alert.assert_not_called()
    planning.propose.assert_not_called()
    resources.propose.assert_not_called()


@pytest.mark.anyio
async def test_critical_decision_falls_back_when_coordinator_cannot_handle_alert():
    coordinator = Mock()
    coordinator.ahandle_alert = AsyncMock(side_effect=TimeoutError)
    graph = make_graph(coordinator_agent=coordinator)

    result = await graph.ainvoke(create_initial_state())

    assert result["decision"].actions[0].action_type == ActionType.STOP_MACHINE
    assert "Reactive fallback applied" in result["decision"].explanation
    assert result["issues"] == [{"stage": "coordinator", "error_type": "TimeoutError"}]
    assert len(result["valid_proposals"]) == 2


@pytest.mark.anyio
async def test_incompatible_initial_decision_cannot_weaken_protection():
    class PermissiveCoordinator:
        async def ahandle_alert(self, alert):
            normal = alert.model_copy(update={"severity": Severity.NORMAL})
            return ReactiveCoordinatorAgent().handle_alert(normal)

    graph = make_graph(coordinator_agent=PermissiveCoordinator())

    result = await graph.ainvoke(create_initial_state())

    assert result["decision"].actions[0].action_type == ActionType.STOP_MACHINE
    assert result["decision"].requires_human_approval
    assert result["issues"] == [{"stage": "coordinator", "error_type": "ValueError"}]


@pytest.mark.anyio
async def test_planning_failure_preserves_state_and_resource_proposal():
    def broken_planning(**kwargs):
        kwargs["machines"].clear()
        kwargs["current_schedule"].assignments.clear()
        raise RuntimeError("Planning failed after mutating its own input.")

    planning = Mock()
    planning.propose = Mock(side_effect=broken_planning)
    graph = make_graph(planning_agent=planning)

    result = await graph.ainvoke(create_initial_state())

    assert result["machines"]
    assert result["current_schedule"].assignments
    assert [proposal.agent for proposal in result["valid_proposals"]] == [
        AgentType.RESOURCES
    ]
    issue = result["issues"][0]
    assert issue["stage"] == "planning"
    assert (
        issue["request_id"] == planning.propose.call_args.kwargs["request"].request_id
    )


@pytest.mark.anyio
async def test_specialized_agent_timeout_allows_next_node_to_finish():
    async def slow_planning(**kwargs):
        await asyncio.Future()

    planning = Mock()
    planning.propose = AsyncMock(side_effect=slow_planning)
    graph = make_graph(planning_agent=planning, agent_timeout=0.2)

    result = await graph.ainvoke(create_initial_state())

    assert [(issue["stage"], issue["error_type"]) for issue in result["issues"]] == [
        ("planning", "TimeoutError")
    ]
    assert [proposal.agent for proposal in result["valid_proposals"]] == [
        AgentType.RESOURCES
    ]


@pytest.mark.anyio
async def test_proposal_from_a_different_request_is_discarded():
    class WrongRequestPlanner:
        async def propose(self, **kwargs):
            proposal = MockPlanningAgent().propose(**kwargs)
            return proposal.model_copy(update={"request_id": "wrong-request"})

    graph = make_graph(planning_agent=WrongRequestPlanner())

    result = await graph.ainvoke(create_initial_state())

    assert [proposal.agent for proposal in result["proposals"]] == [AgentType.RESOURCES]
    assert result["issues"][0]["stage"] == "planning"
    assert result["issues"][0]["error_type"] == "ValueError"


@pytest.mark.anyio
async def test_validation_failure_does_not_discard_other_valid_proposals():
    agent = MockResourceAgent()
    resources = Mock(wraps=agent)

    def validate(**kwargs):
        if kwargs["proposal"].agent == AgentType.PLANNING:
            raise ConnectionError
        return agent.validate_proposal(**kwargs)

    resources.validate_proposal = Mock(side_effect=validate)
    graph = make_graph(resource_agent=resources)

    result = await graph.ainvoke(create_initial_state())

    first = result["proposals"][0]
    assert [proposal.agent for proposal in result["valid_proposals"]] == [
        AgentType.RESOURCES
    ]
    assert result["issues"] == [
        {
            "stage": "validation",
            "error_type": "ConnectionError",
            "request_id": first.request_id,
            "proposal_id": first.proposal_id,
        }
    ]


@pytest.mark.anyio
async def test_native_cancellation_reaches_coordinator_without_running_planner():
    started, finished = asyncio.Event(), asyncio.Event()

    async def handle_alert(alert):
        started.set()
        try:
            await asyncio.Future()
        finally:
            finished.set()

    coordinator = Mock()
    coordinator.ahandle_alert = AsyncMock(side_effect=handle_alert)
    planning = Mock()
    graph = make_graph(coordinator_agent=coordinator, planning_agent=planning)
    task = asyncio.create_task(graph.ainvoke(create_initial_state()))
    try:
        await asyncio.wait_for(started.wait(), timeout=5)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    assert finished.is_set()
    planning.propose.assert_not_called()


@pytest.mark.anyio
async def test_astream_emits_each_node_of_one_workflow():
    supervision = Mock(wraps=MockSupervisionAgent(Severity.CRITICAL))
    graph = make_graph(supervision_agent=supervision)
    updates = [
        next(iter(update))
        async for update in graph.astream(create_initial_state(), stream_mode="updates")
    ]

    assert updates == [
        "supervision",
        "coordinator",
        "planning",
        "resources",
        "validation",
    ]
    supervision.analyze.assert_called_once()
