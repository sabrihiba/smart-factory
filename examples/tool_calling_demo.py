import asyncio
import logging

from agents.coordinator.industrial_context import IndustrialContext
from agents.coordinator.tool_agent import ToolCoordinatorAgent
from shared.enums import MachineStatus, Severity
from shared.schemas import (
    AnomalyAlert,
    Machine,
    ProductionSchedule,
    SensorReading,
)


async def main():

    logging.basicConfig(level=logging.INFO)

    machines = [
        Machine(
            machine_id="M1",
            name="Cutting Machine",
            station="cutting",
            status=MachineStatus.AVAILABLE,
            severity=Severity.NORMAL,
            compatible_operations=["cutting"],
            capacity=100,
        ),
        Machine(
            machine_id="M2",
            name="Machining Machine A",
            station="machining",
            status=MachineStatus.UNAVAILABLE,
            severity=Severity.CRITICAL,
            compatible_operations=["machining"],
            capacity=120,
        ),
        Machine(
            machine_id="M3",
            name="Machining Machine B",
            station="machining",
            status=MachineStatus.AVAILABLE,
            severity=Severity.NORMAL,
            compatible_operations=["machining"],
            capacity=110,
        ),
        Machine(
            machine_id="M4",
            name="Assembly Machine",
            station="assembly",
            status=MachineStatus.BUSY,
            severity=Severity.NORMAL,
            compatible_operations=["assembly"],
            capacity=90,
        ),
    ]

    reading = SensorReading(
        machine_id="M2",
        temperature=98.0,
        vibration=7.8,
        rpm=1500,
    )

    context = IndustrialContext(
        machines=machines,
        sensor_readings=[reading],
        current_schedule=ProductionSchedule(
            schedule_id="SCH-001",
            assignments=[],
        ),
    )

    alert = AnomalyAlert(
        machine_id="M2",
        severity=Severity.CRITICAL,
        confidence=0.96,
        description=(
            "Critical anomaly detected during machining. "
            "Investigate machine status and compatible alternatives."
        ),
        sensor_reading=reading,
        model_version="demo-v1",
    )

    async with ToolCoordinatorAgent(context=context) as agent:
        print(f"Agent: {agent.name}")

        print("\n=== AVAILABLE TOOLS ===")

        for tool in agent.tools:
            print(f"- {tool.name}")

        print("\n=== COORDINATOR DECISION ===")

        decision = await agent.ahandle_alert(alert)

        print(decision.model_dump_json(indent=2))


if __name__ == "__main__":
    asyncio.run(main())
