from types import SimpleNamespace

import pytest

pytest.importorskip("xgboost")

from agents.supervision.cooler import CoolerSupervisionAgent  # noqa: E402
from models.cooler_inference import CoolerPredictor  # noqa: E402
from shared.enums import Severity  # noqa: E402
from shared.schemas import AnomalyAlert, SensorReading  # noqa: E402


def test_cooler_agent_uses_cycle_source_and_returns_shared_alert():
    reading = SensorReading(machine_id="M1", temperature=54.0)
    samples = [1.0, 2.0]

    def resolve_cycle(requested):
        assert requested == reading
        return samples

    def predict(received):
        assert received is samples
        return SimpleNamespace(
            severity="CRITICAL", confidence=0.8, model_version="test-model"
        )

    agent = CoolerSupervisionAgent(SimpleNamespace(predict=predict), resolve_cycle)
    alert = AnomalyAlert.model_validate_json(agent.analyze(reading).model_dump_json())

    assert alert.sensor_reading == reading
    assert alert.machine_id == "M1"
    assert alert.severity == Severity.CRITICAL
    assert alert.confidence == 0.8
    assert alert.model_version == "test-model"


def test_committed_model_loads_for_inference():
    predictor = CoolerPredictor()
    assert predictor.model_version.startswith("cooler_raw_xgboost-")
