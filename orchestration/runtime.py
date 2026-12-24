import asyncio
import os
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from math import isfinite

from langgraph.checkpoint.memory import InMemorySaver

from agents.coordinator.industrial_context import (
    ContextStamp,
    IndustrialContextProvider,
)
from agents.coordinator.mcp_agent import MCPCoordinatorAgent
from agents.coordinator.reactive_agent import ReactiveCoordinatorAgent
from integrations.a2a.adapters import (
    RemotePlanningAgent,
    RemoteResourceAgent,
    RemoteSupervisionAgent,
)
from integrations.a2a.client import A2AAgentClient
from integrations.mcp.client import IndustrialMCPClient
from negotiation.arbitration import NegotiationPolicy
from orchestration.approval import ApprovalPolicy
from orchestration.graph import create_industrial_graph
from orchestration.persistence import WorkflowRunner, checkpoint_serializer
from orchestration.state import IndustrialState
from shared.interfaces import (
    PlanningAgentInterface,
    ResourceAgentInterface,
    SupervisionAgentInterface,
)


@dataclass(frozen=True)
class AgentEndpoints:
    supervision: str | None = None
    planning: str | None = None
    resources: str | None = None

    @classmethod
    def from_environment(cls):
        return cls(
            supervision=os.getenv("A2A_SUPERVISION_URL") or None,
            planning=os.getenv("A2A_PLANNING_URL") or None,
            resources=os.getenv("A2A_RESOURCES_URL") or None,
        )


@dataclass(frozen=True)
class LocalAgents:
    supervision: SupervisionAgentInterface | None = None
    planning: PlanningAgentInterface | None = None
    resources: ResourceAgentInterface | None = None


class AgentUnavailable(ValueError):
    """A source or specialized agent was not configured for this workflow."""


@dataclass(frozen=True)
class IndustrialRuntime:
    runner: WorkflowRunner
    state: IndustrialState
    context: ContextStamp


@asynccontextmanager
async def open_runtime(
    provider: IndustrialContextProvider,
    machine_id: str,
    *,
    endpoints: AgentEndpoints | None = None,
    local: LocalAgents | None = None,
    mcp_client: IndustrialMCPClient | None = None,
    llm=None,
    agent_timeout: float = 15,
    checkpointer=None,
    approval_policy: ApprovalPolicy | None = None,
):
    """Bind existing agents and one authoritative context to a workflow."""
    if not isfinite(agent_timeout) or agent_timeout <= 0:
        raise ValueError("Agent timeout must be finite and positive.")
    endpoints = (
        endpoints if endpoints is not None else AgentEndpoints.from_environment()
    )
    local = local if local is not None else LocalAgents()
    agents = {}
    for name, adapter in (
        ("supervision", RemoteSupervisionAgent),
        ("planning", RemotePlanningAgent),
        ("resources", RemoteResourceAgent),
    ):
        url = getattr(endpoints, name)
        agent = (
            adapter(A2AAgentClient(url, timeout=agent_timeout))
            if url
            else getattr(local, name)
        )
        if agent is None:
            raise AgentUnavailable(f"Configure the {name} agent or its A2A endpoint.")
        agents[name] = agent

    if approval_policy is not None and approval_policy.provider is not provider:
        raise ValueError("Approval and workflow must use the same context provider.")

    async with asyncio.timeout(agent_timeout):
        snapshot = await asyncio.to_thread(provider.snapshot)
    stamp = snapshot.stamp
    stamp.require_fresh(300)
    readings = [
        reading
        for reading in snapshot.sensor_readings
        if reading.machine_id == machine_id
    ]
    if not readings or not any(
        machine.machine_id == machine_id for machine in snapshot.machines
    ):
        raise AgentUnavailable(
            "The context contains no reading for the selected machine."
        )
    state: IndustrialState = {
        "sensor_reading": max(readings, key=lambda reading: reading.timestamp),
        "machines": snapshot.machines,
        "orders": snapshot.orders,
        "operations": snapshot.operations,
        "current_schedule": snapshot.current_schedule,
    }

    async with AsyncExitStack() as resources:
        if checkpointer is None:
            checkpointer = InMemorySaver(serde=checkpoint_serializer())
        coordinator = ReactiveCoordinatorAgent()
        if mcp_client is not None:
            coordinator = await resources.enter_async_context(
                MCPCoordinatorAgent(
                    mcp_client=mcp_client, llm=llm, expected_context=stamp
                )
            )
        graph = create_industrial_graph(
            agents["supervision"],
            coordinator,
            agents["planning"],
            agents["resources"],
            negotiation_policy=NegotiationPolicy(),
            approval_policy=approval_policy,
            checkpointer=checkpointer,
            agent_timeout=agent_timeout,
        )
        yield IndustrialRuntime(WorkflowRunner(graph), state, stamp)
