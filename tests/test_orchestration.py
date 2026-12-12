from unittest.mock import Mock

import pytest

from agents.coordinator.reactive_agent import (
    ReactiveCoordinatorAgent,
)
from agents.mocks import (
    MockPlanningAgent,
    MockResourceAgent,
    MockSupervisionAgent,
)
from examples.langgraph_demo import create_initial_state
from orchestration.graph import create_industrial_graph
from shared.enums import ActionType, DecisionStatus, Severity


def create_test_graph(severity: Severity):

    return create_industrial_graph(
        supervision_agent=MockSupervisionAgent(severity=severity),
        coordinator_agent=ReactiveCoordinatorAgent(),
        planning_agent=MockPlanningAgent(),
        resource_agent=MockResourceAgent(),
    )


@pytest.mark.parametrize(
    "severity",
    [
        Severity.NORMAL,
        Severity.WARNING,
        Severity.CRITICAL,
    ],
)
def test_supervision_integration(severity):

    graph = create_test_graph(severity)

    result = graph.invoke(create_initial_state(severity))

    assert result["alert"].severity == severity

    assert result["alert"].machine_id == "M2"


def test_normal_workflow():

    graph = create_test_graph(Severity.NORMAL)

    result = graph.invoke(create_initial_state(Severity.NORMAL))

    assert result["proposals"] == []

    assert result["valid_proposals"] == []

    assert result["decision"].actions[0].action_type == (ActionType.CONTINUE_PRODUCTION)


def test_warning_workflow():

    graph = create_test_graph(Severity.WARNING)

    result = graph.invoke(create_initial_state(Severity.WARNING))

    assert result["decision"].actions[0].action_type == (ActionType.REDUCE_SPEED)

    assert len(result["proposals"]) == 2


def test_critical_workflow():

    graph = create_test_graph(Severity.CRITICAL)

    result = graph.invoke(create_initial_state())

    actions = [action.action_type for action in result["decision"].actions]

    assert ActionType.STOP_MACHINE in actions

    assert ActionType.RESCHEDULE in actions

    assert len(result["proposals"]) == 2

    assert len(result["valid_proposals"]) == 2


def test_proposal_traceability():

    graph = create_test_graph(Severity.CRITICAL)

    result = graph.invoke(create_initial_state())

    for proposal in result["proposals"]:
        assert proposal.negotiation_id == result["negotiation_id"]


def test_no_available_alternative():

    graph = create_test_graph(Severity.CRITICAL)

    state = create_initial_state()

    state["machines"] = [state["machines"][0]]

    result = graph.invoke(state)

    assert len(result["proposals"]) == 2

    assert result["valid_proposals"] == []

    assert all(not proposal.feasible for proposal in result["proposals"])


def test_normal_skips_specialized_agents():

    planning = Mock()

    resources = Mock()

    graph = create_industrial_graph(
        supervision_agent=MockSupervisionAgent(severity=Severity.NORMAL),
        coordinator_agent=ReactiveCoordinatorAgent(),
        planning_agent=planning,
        resource_agent=resources,
    )

    graph.invoke(create_initial_state(Severity.NORMAL))

    planning.propose.assert_not_called()

    resources.propose.assert_not_called()

    resources.validate_proposal.assert_not_called()


def test_decision_remains_pending():

    graph = create_test_graph(Severity.CRITICAL)

    result = graph.invoke(create_initial_state())

    decision = result["decision"]

    assert decision.status == DecisionStatus.PENDING

    assert decision.requires_human_approval is True

    assert decision.alert_id == result["alert"].alert_id
