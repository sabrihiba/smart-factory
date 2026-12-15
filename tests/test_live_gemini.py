import os

import pytest

from agents.coordinator.llm_agent import LLMCoordinatorAgent
from agents.coordinator.schemas import CoordinatorAnalysis
from agents.mocks import MockSupervisionAgent
from integrations.mcp.demo_context import create_demo_provider
from shared.enums import Severity


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
@pytest.mark.skipif(
    os.getenv("SMART_FACTORY_LIVE_GEMINI") != "1",
    reason="Opt-in Gemini smoke test requires configured credentials.",
)
async def test_live_gemini_structured_output():
    reading = create_demo_provider(Severity.WARNING).snapshot().sensor_readings[0]
    alert = MockSupervisionAgent(Severity.WARNING).analyze(reading)
    async with LLMCoordinatorAgent() as coordinator:
        assert isinstance(await coordinator.aanalyze_alert(alert), CoordinatorAnalysis)
