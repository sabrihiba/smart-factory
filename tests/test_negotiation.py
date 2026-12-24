import pytest

from agents.coordinator.reactive_agent import ReactiveCoordinatorAgent
from agents.mocks import MockPlanningAgent, MockResourceAgent, MockSupervisionAgent
from examples.langgraph_demo import create_initial_state
from negotiation.arbitration import NegotiationPolicy
from orchestration.graph import create_industrial_graph
from shared.enums import ActionType, MessageType, Severity


@pytest.fixture
def anyio_backend():
    return "asyncio"


def graph(policy):
    return create_industrial_graph(
        MockSupervisionAgent(Severity.CRITICAL),
        ReactiveCoordinatorAgent(),
        MockPlanningAgent(),
        MockResourceAgent(),
        negotiation_policy=policy,
    )


@pytest.mark.anyio
async def test_conflict_is_bounded_and_selection_is_audited():
    result = await graph(NegotiationPolicy()).ainvoke(create_initial_state())
    assert len(result["negotiation_rounds"]) == 2
    assert result["negotiation_rounds"][0]["conflict"]
    assert result["negotiation_outcome"] == "selected"
    assert result["decision"].requires_human_approval
    assert result["decision"].actions[-1].target_machine_id == "M4"
    kinds = [message.message_type for message in result["message_history"]]
    assert kinds.count(MessageType.COUNTER_PROPOSAL) == 2
    assert kinds.count(MessageType.ACCEPT) == 1
    assert kinds.count(MessageType.REJECT) == 3


@pytest.mark.anyio
async def test_unavailable_target_keeps_protection():
    state = create_initial_state()
    state["machines"] = [
        machine for machine in state["machines"] if machine.machine_id == "M2"
    ]
    result = await graph(NegotiationPolicy(max_rounds=1)).ainvoke(state)
    assert result["negotiation_outcome"] == "no_feasible_proposal"
    assert result["decision"].selected_proposal_id is None
    assert result["decision"].actions[0].action_type == ActionType.STOP_MACHINE
