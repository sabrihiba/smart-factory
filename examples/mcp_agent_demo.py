import argparse
import asyncio
import logging

from agents.coordinator.mcp_agent import MCPCoordinatorAgent
from integrations.mcp.client import IndustrialMCPClient
from shared.enums import Severity
from shared.schemas import AnomalyAlert, SensorReading


async def main():

    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(
        description="Run the MCP-enabled Gemini coordinator."
    )
    parser.add_argument(
        "--url", help="Connect to a running Streamable HTTP MCP endpoint."
    )
    args = parser.parse_args()

    reading = SensorReading(
        machine_id="M2",
        temperature=98.0,
        vibration=7.8,
        rpm=1500,
    )

    alert = AnomalyAlert(
        machine_id="M2",
        severity=Severity.CRITICAL,
        confidence=0.96,
        description=(
            "Critical anomaly detected during machining. "
            "Investigate machine status and available "
            "compatible alternatives."
        ),
        sensor_reading=reading,
        model_version="demo-v1",
    )

    client = IndustrialMCPClient(url=args.url)
    async with MCPCoordinatorAgent(mcp_client=client) as agent:
        print(f"Agent: {agent.name}")
        print("\n=== COORDINATOR DECISION ===")
        decision = await agent.ahandle_alert(alert)
        print(decision.model_dump_json(indent=2))


if __name__ == "__main__":
    asyncio.run(main())
