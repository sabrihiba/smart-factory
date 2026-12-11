import logging

from agents.coordinator.mcp_agent import MCPCoordinatorAgent
from shared.enums import Severity
from shared.schemas import AnomalyAlert, SensorReading


def main():

    logging.basicConfig(level=logging.INFO)

    agent = MCPCoordinatorAgent()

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

    print(f"Agent: {agent.name}")

    print("\n=== DISCOVERED MCP TOOLS ===")

    for tool in agent._discover_tools():
        print(f"- {tool['name']}")

    print("\n=== MCP ANALYSIS ===")

    analysis = agent.analyze_alert(alert)

    print(analysis.model_dump_json(indent=2))

    print("\n=== VALIDATED DECISION ===")

    decision = agent.fallback_agent.handle_alert(alert)

    decision = agent._build_safe_decision(
        decision,
        analysis,
    )

    print(decision.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
