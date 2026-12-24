from functools import partial
from math import isfinite

from langchain_core.runnables import RunnableLambda
from langgraph.graph import END, START, StateGraph

from agents.coordinator.async_compat import run_sync
from communication.service import CommunicationService
from negotiation.arbitration import NegotiationPolicy
from orchestration.approval import ApprovalPolicy
from orchestration.nodes import AsyncCoordinator, IndustrialNodes
from orchestration.state import IndustrialState
from shared.interfaces import (
    CoordinatorAgentInterface,
    PlanningAgentInterface,
    ResourceAgentInterface,
    SupervisionAgentInterface,
)


def _invoke_sync(node, state: IndustrialState) -> dict:
    return run_sync(node, state, legacy=True)


def create_industrial_graph(
    supervision_agent: SupervisionAgentInterface,
    coordinator_agent: CoordinatorAgentInterface | AsyncCoordinator,
    planning_agent: PlanningAgentInterface,
    resource_agent: ResourceAgentInterface,
    *,
    agent_timeout: float = 30.0,
    coordinator_timeout: float = 150.0,
    communication_service: CommunicationService | None = None,
    negotiation_policy: NegotiationPolicy | None = None,
    checkpointer=None,
    interrupt_before: list[str] | None = None,
    approval_policy: ApprovalPolicy | None = None,
):
    """Build the sequential workflow with native async and legacy sync entry points."""
    for label, timeout in (
        ("agent_timeout", agent_timeout),
        ("coordinator_timeout", coordinator_timeout),
    ):
        if not isfinite(timeout) or timeout <= 0:
            raise ValueError(f"{label} must be finite and positive.")

    if approval_policy is not None and checkpointer is None:
        raise ValueError("Human approval requires a checkpointer.")

    nodes = IndustrialNodes(
        supervision_agent=supervision_agent,
        coordinator_agent=coordinator_agent,
        planning_agent=planning_agent,
        resource_agent=resource_agent,
        agent_timeout=agent_timeout,
        coordinator_timeout=coordinator_timeout,
        communication_service=communication_service,
        negotiation_policy=negotiation_policy,
        approval_policy=approval_policy,
    )
    builder = StateGraph(IndustrialState)
    previous = START
    steps = [
        ("supervision", nodes.supervision_node),
        ("coordinator", nodes.coordinator_node),
        ("planning", nodes.planning_node),
        ("resources", nodes.resources_node),
        ("validation", nodes.validation_node),
    ]
    if negotiation_policy is not None:
        steps.append(("arbitration", nodes.arbitration_node))
    if approval_policy is not None:
        steps.extend(
            [
                ("prepare_approval", nodes.prepare_approval_node),
                ("human_approval", nodes.human_approval_node),
            ]
        )
    for name, node in steps:
        builder.add_node(
            name, RunnableLambda(partial(_invoke_sync, node), afunc=node, name=name)
        )
        builder.add_edge(previous, name)
        previous = name
    builder.add_edge(previous, END)
    return builder.compile(checkpointer=checkpointer, interrupt_before=interrupt_before)
