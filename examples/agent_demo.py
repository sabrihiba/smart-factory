from agents.coordinator.reactive_agent import ReactiveCoordinatorAgent
from shared.enums import Severity
from shared.schemas import AnomalyAlert, SensorReading


def main():
    agent = ReactiveCoordinatorAgent()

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
            confidence=0.95,
            description=f"Simulated {severity.value} condition.",
            sensor_reading=reading,
            model_version="demo-v1",
        )

        decision = agent.handle_alert(alert)

        print("\n" + "=" * 50)
        print(f"SCENARIO: {severity.value.upper()}")
        print("=" * 50)

        print(decision.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
