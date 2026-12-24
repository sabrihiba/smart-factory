import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix
from sklearn.model_selection import GroupKFold, cross_val_predict

from models.cooler_dataset import (
    CSV_PATH,
    CYCLE_COUNT,
    DATA_DIR,
    FEATURE_COLUMNS,
    load_sensor,
)
from models.train_cooler_baseline import CLASSES, create_classifier, split_holdout

WINDOW_SAMPLES = 10
TEMPERATURE_CHANGE = "ts1_mean_change_c"


def main():
    dataset = pd.read_csv(CSV_PATH)
    cycle_ids = dataset["cycle_id"].to_numpy()
    if not np.array_equal(np.sort(cycle_ids), np.arange(1, CYCLE_COUNT + 1)):
        raise ValueError("The CSV must contain each source cycle exactly once.")

    baseline = dataset.loc[:, list(FEATURE_COLUMNS)]
    class_ids = {name: index for index, name in enumerate(CLASSES)}
    target = dataset["cooler_state"].map(class_ids).astype(int)
    groups = dataset["test_configuration"]
    development_rows, _ = split_holdout(baseline, target, groups)

    temperatures = load_sensor(DATA_DIR, "TS1", 60)[cycle_ids - 1]
    # TS1 is sampled at 1 Hz, so each average represents ten seconds.
    initial_mean = temperatures[:, :WINDOW_SAMPLES].mean(axis=1)
    final_mean = temperatures[:, -WINDOW_SAMPLES:].mean(axis=1)
    candidate = baseline.copy()
    candidate[TEMPERATURE_CHANGE] = final_mean - initial_mean

    y = target.iloc[development_rows]
    development_groups = groups.iloc[development_rows]
    folds = list(
        GroupKFold(n_splits=5).split(
            baseline.iloc[development_rows], y, development_groups
        )
    )
    critical = class_ids["CRITICAL"]
    print(
        f"Validation: {len(y)} cycles, {development_groups.nunique()} groups, "
        f"{(y == critical).sum()} critical cycles"
    )

    for name, features in (
        ("Baseline (6 features)", baseline),
        ("With temperature change (7 features)", candidate),
    ):
        predictions = cross_val_predict(
            create_classifier(), features.iloc[development_rows], y, cv=folds
        )
        matrix = confusion_matrix(y, predictions, labels=range(len(CLASSES)))
        true_critical = matrix[critical, critical]
        false_alerts = matrix[:, critical].sum() - true_critical
        missed_critical = matrix[critical, :].sum() - true_critical
        print(f"\n{name}")
        print(pd.DataFrame(matrix, index=CLASSES, columns=CLASSES).to_string())
        print(
            f"False critical alerts: {false_alerts} "
            f"| Missed critical cycles: {missed_critical} "
            f"| Total errors: {len(y) - np.trace(matrix)}"
        )


if __name__ == "__main__":
    main()
