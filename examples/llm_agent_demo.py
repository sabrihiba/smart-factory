import asyncio

from agents.coordinator.llm_agent import LLMCoordinatorAgent
from shared.enums import Severity
from shared.schemas import AnomalyAlert, SensorReading


async def main():
    async with LLMCoordinatorAgent() as agent:
        await run_scenarios(agent)


async def run_scenarios(agent: LLMCoordinatorAgent) -> None:
    scenarios = [
        (Severity.NORMAL, 45.0, 1.2),
        (Severity.WARNING, 72.0, 3.5),
        (Severity.CRITICAL, 98.0, 7.8),
    ]

    print(f"Agent: {agent.name}")
    print(f"Objective: {agent.objective}")

    for severity, temperature, vibration in scenarios:
        reading = SensorReading(
            machine_id="M2",
            temperature=temperature,
            vibration=vibration,
            rpm=1500,
        )

        alert = AnomalyAlert(
            machine_id=reading.machine_id,
            severity=severity,
            confidence=0.96,
            description=(f"Simulated {severity.value} condition."),
            sensor_reading=reading,
            model_version="demo-v1",
        )

        print("\n" + "=" * 50)
        print(f"SCENARIO: {severity.value.upper()}")
        print("=" * 50)

        decision = await agent.ahandle_alert(alert)

        print(decision.model_dump_json(indent=2))


if __name__ == "__main__":
    asyncio.run(main())
