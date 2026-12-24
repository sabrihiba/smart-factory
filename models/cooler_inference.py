import json
from dataclasses import dataclass
from hashlib import sha256

import numpy as np
from xgboost import XGBClassifier

from models.cooler_dataset import SENSORS
from models.train_cooler_baseline import CLASSES
from models.train_cooler_raw import RAW_MODEL_PATH


@dataclass(frozen=True)
class CoolerPrediction:
    severity: str
    confidence: float
    probabilities: dict[str, float]
    model_version: str


class CoolerPredictor:
    def __init__(self, model_path=RAW_MODEL_PATH):
        model_data = model_path.read_bytes()
        self.model_version = f"{model_path.stem}-{sha256(model_data).hexdigest()[:12]}"
        self.model = XGBClassifier(device="cpu", n_jobs=2)
        self.model.load_model(bytearray(model_data))

        booster = self.model.get_booster()
        expected_layout = [[name, count] for name, count in SENSORS.items()]
        if json.loads(booster.attr("sensor_layout") or "null") != expected_layout:
            raise ValueError(
                "The model sensor layout does not match the raw measurements."
            )
        if booster.attr("cooler_classes") != ",".join(CLASSES):
            raise ValueError(
                "The model classes do not match the expected severity labels."
            )
        if booster.num_features() != sum(SENSORS.values()):
            raise ValueError(
                "The model feature count does not match the sensor layout."
            )

    def predict(self, samples):
        features = np.asarray(samples, dtype=np.float32)
        if (
            features.shape != (sum(SENSORS.values()),)
            or not np.isfinite(features).all()
        ):
            raise ValueError("Expected one complete cycle of finite raw measurements.")

        scores = self.model.predict_proba(features.reshape(1, -1))[0]
        probabilities = dict(zip(CLASSES, map(float, scores), strict=True))
        severity = CLASSES[int(scores.argmax())]
        return CoolerPrediction(
            severity, probabilities[severity], probabilities, self.model_version
        )
