import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold
from xgboost import DMatrix

from models.cooler_dataset import CSV_PATH, CYCLE_COUNT, FEATURE_COLUMNS
from models.train_cooler_baseline import CLASSES, split_holdout
from models.train_cooler_raw import load_raw_features, train_on_gpu


def validate_on_gpu(features, target, folds):
    predictions = np.empty(len(target), dtype=int)
    for train, validation in folds:
        model = train_on_gpu(features[train], target[train])
        booster = model.get_booster()
        probabilities = booster.predict(DMatrix(features[validation]))
        predictions[validation] = probabilities.argmax(axis=1)
    return predictions


def main():
    dataset = pd.read_csv(CSV_PATH)
    cycle_ids = dataset["cycle_id"].to_numpy()
    if not np.array_equal(np.sort(cycle_ids), np.arange(1, CYCLE_COUNT + 1)):
        raise ValueError("The CSV must contain each source cycle exactly once.")

    baseline = dataset.loc[:, list(FEATURE_COLUMNS)].to_numpy(dtype=np.float32)
    class_ids = {name: index for index, name in enumerate(CLASSES)}
    target = dataset["cooler_state"].map(class_ids).to_numpy(dtype=int)
    groups = dataset["test_configuration"]
    development, _ = split_holdout(baseline, target, groups)
    actual = target[development]
    configurations = groups.iloc[development]
    folds = list(
        GroupKFold(n_splits=5).split(baseline[development], actual, configurations)
    )

    # Each row keeps every sample in source order within each sensor.
    raw = load_raw_features(cycle_ids[development])
    critical = class_ids["CRITICAL"]
    print(
        f"Validation: {len(actual)} cycles, {configurations.nunique()} configurations, "
        f"{(actual == critical).sum()} critical cycles",
        flush=True,
    )

    for name, features in (
        ("Cycle summaries", baseline[development]),
        ("Raw measurements", raw),
    ):
        predicted = validate_on_gpu(features, actual, folds)
        false_alerts = ((actual != critical) & (predicted == critical)).sum()
        missed = ((actual == critical) & (predicted != critical)).sum()
        early_sequence = (cycle_ids[development] <= 210) & (predicted == critical)
        first_alerts = cycle_ids[development][early_sequence]
        first_alert = first_alerts.min() if first_alerts.size else "none"
        print(
            f"{name} ({features.shape[1]} inputs, CUDA): "
            f"false critical alerts={false_alerts}, missed critical cycles={missed}, "
            f"first alert in cycles 1-210={first_alert}",
            flush=True,
        )


if __name__ == "__main__":
    main()
