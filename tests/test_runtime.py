import pytest

from agents.mocks import MockPlanningAgent, MockResourceAgent, MockSupervisionAgent
from integrations.mcp.demo_context import create_demo_provider
from orchestration.persistence import new_thread_id
from orchestration.runtime import (
    AgentEndpoints,
    AgentUnavailable,
    LocalAgents,
    open_runtime,
)
from shared.enums import Severity


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_runtime_binds_existing_agents_and_provider():
    provider = create_demo_provider()
    local = LocalAgents(
        MockSupervisionAgent(Severity.CRITICAL),
        MockPlanningAgent(),
        MockResourceAgent(),
    )
    async with open_runtime(
        provider, "M2", endpoints=AgentEndpoints(), local=local
    ) as runtime:
        assert runtime.context == provider.snapshot().stamp
        output = await runtime.runner.start(new_thread_id(), runtime.state)
    assert output["alert"].machine_id == "M2"
    assert output["negotiation_outcome"] == "selected"


@pytest.mark.anyio
async def test_runtime_requires_explicit_agents_without_inventing_fallbacks():
    with pytest.raises(AgentUnavailable, match="supervision"):
        async with open_runtime(
            create_demo_provider(), "M2", endpoints=AgentEndpoints()
        ):
            pytest.fail("Missing agent was silently replaced")
