from shared.enums import Severity
from shared.schemas import AnomalyAlert, SensorReading


class MockSupervisionAgent:
    def __init__(
        self,
        severity: Severity = Severity.NORMAL,
        confidence: float = 0.95,
    ):
        self.name = "Mock Supervision Agent"
        self.severity = severity
        self.confidence = confidence

    def analyze(
        self,
        reading: SensorReading,
    ) -> AnomalyAlert:

        return AnomalyAlert(
            machine_id=reading.machine_id,
            severity=self.severity,
            confidence=self.confidence,
            description=(
                f"Simulated {self.severity.value} condition on {reading.machine_id}."
            ),
            sensor_reading=reading,
            model_version="mock-v1",
        )
