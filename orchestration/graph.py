from langgraph.graph import END, START, StateGraph

from orchestration.nodes import IndustrialNodes
from orchestration.state import IndustrialState
from shared.interfaces import (
    CoordinatorAgentInterface,
    PlanningAgentInterface,
    ResourceAgentInterface,
    SupervisionAgentInterface,
)


def create_industrial_graph(
    supervision_agent: SupervisionAgentInterface,
    coordinator_agent: CoordinatorAgentInterface,
    planning_agent: PlanningAgentInterface,
    resource_agent: ResourceAgentInterface,
):

    nodes = IndustrialNodes(
        supervision_agent=supervision_agent,
        coordinator_agent=coordinator_agent,
        planning_agent=planning_agent,
        resource_agent=resource_agent,
    )

    builder = StateGraph(IndustrialState)

    # Register nodes

    builder.add_node(
        "supervision",
        nodes.supervision_node,
    )

    builder.add_node(
        "coordinator",
        nodes.coordinator_node,
    )

    builder.add_node(
        "planning",
        nodes.planning_node,
    )

    builder.add_node(
        "resources",
        nodes.resources_node,
    )

    builder.add_node(
        "validation",
        nodes.validation_node,
    )

    # Define execution order

    builder.add_edge(
        START,
        "supervision",
    )

    builder.add_edge(
        "supervision",
        "coordinator",
    )

    builder.add_edge(
        "coordinator",
        "planning",
    )

    builder.add_edge(
        "planning",
        "resources",
    )

    builder.add_edge(
        "resources",
        "validation",
    )

    builder.add_edge(
        "validation",
        END,
    )

    return builder.compile()
