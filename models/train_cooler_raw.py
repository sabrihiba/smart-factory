import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix
from xgboost import DMatrix, XGBClassifier

from models.cooler_dataset import CSV_PATH, CYCLE_COUNT, DATA_DIR, SENSORS, load_sensor
from models.train_cooler_baseline import (
    CLASSES,
    MODEL_PATH,
    create_classifier,
    split_holdout,
)

RAW_MODEL_PATH = MODEL_PATH.with_name("cooler_raw_xgboost.json")


def load_raw_features(cycle_ids):
    source_rows = cycle_ids - 1
    return np.concatenate(
        [
            load_sensor(DATA_DIR, sensor, count)[source_rows].astype(np.float32)
            for sensor, count in SENSORS.items()
        ],
        axis=1,
    )


def train_on_gpu(features, target):
    model = create_classifier(device="cuda")
    model.fit(features, target)
    device = json.loads(model.get_booster().save_config())["learner"]["generic_param"][
        "device"
    ]
    if not device.startswith("cuda"):
        raise RuntimeError(
            f"XGBoost ran on {device}. Training this model requires CUDA."
        )
    return model


def main():
    dataset = pd.read_csv(CSV_PATH)
    cycle_ids = dataset["cycle_id"].to_numpy()
    if not np.array_equal(np.sort(cycle_ids), np.arange(1, CYCLE_COUNT + 1)):
        raise ValueError("The CSV must contain each source cycle exactly once.")

    features = load_raw_features(cycle_ids)
    class_ids = {name: index for index, name in enumerate(CLASSES)}
    target = dataset["cooler_state"].map(class_ids).to_numpy(dtype=int)
    groups = dataset["test_configuration"]
    train, test = split_holdout(features, target, groups)

    model = train_on_gpu(features[train], target[train])
    booster = model.get_booster()
    test_data = DMatrix(features[test])
    predictions = booster.predict(test_data).argmax(axis=1)
    matrix = confusion_matrix(target[test], predictions, labels=range(len(CLASSES)))
    print(
        f"Holdout: {len(test)} cycles from {groups.iloc[test].nunique()} configurations"
    )
    print(pd.DataFrame(matrix, index=CLASSES, columns=CLASSES).to_string())

    booster.set_attr(
        cooler_classes=",".join(CLASSES),
        sensor_layout=json.dumps(list(SENSORS.items())),
    )
    RAW_MODEL_PATH.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=RAW_MODEL_PATH.parent) as temporary_dir:
        candidate = Path(temporary_dir) / RAW_MODEL_PATH.name
        model.save_model(candidate)
        reloaded = XGBClassifier(device="cpu", n_jobs=2)
        reloaded.load_model(candidate)
        np.testing.assert_array_equal(
            reloaded.get_booster().predict(test_data).argmax(axis=1), predictions
        )
        candidate.replace(RAW_MODEL_PATH)
    print(f"Raw model saved and verified: {RAW_MODEL_PATH}")


if __name__ == "__main__":
    main()
