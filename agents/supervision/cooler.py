from collections.abc import Callable

from numpy.typing import ArrayLike

from models.cooler_inference import CoolerPredictor
from shared.enums import Severity
from shared.schemas import AnomalyAlert, SensorReading


class CoolerSupervisionAgent:
    """Report the condition of a cooler from its corresponding raw cycle."""

    def __init__(
        self,
        predictor: CoolerPredictor,
        resolve_cycle: Callable[[SensorReading], ArrayLike],
    ):
        self.predictor = predictor
        self.resolve_cycle = resolve_cycle

    def analyze(self, reading: SensorReading) -> AnomalyAlert:
        prediction = self.predictor.predict(self.resolve_cycle(reading))
        severity = Severity(prediction.severity.lower())
        return AnomalyAlert(
            machine_id=reading.machine_id,
            severity=severity,
            confidence=prediction.confidence,
            description=(
                f"Hydraulic cooler {reading.machine_id}: {severity.value}."
            ),
            sensor_reading=reading,
            model_version=prediction.model_version,
        )
