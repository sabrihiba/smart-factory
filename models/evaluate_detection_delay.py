import pandas as pd
from sklearn.model_selection import GroupKFold, cross_val_predict

from models.cooler_dataset import CSV_PATH, FEATURE_COLUMNS
from models.train_cooler_baseline import CLASSES, create_classifier, split_holdout


def critical_sequences(validation, critical_class):
    critical = validation.loc[validation["actual"] == critical_class].sort_values(
        "cycle_id"
    )
    starts = critical["cycle_id"].diff().ne(1) | critical["test_configuration"].ne(
        critical["test_configuration"].shift()
    )
    return critical.groupby(starts.cumsum(), sort=False)


def main():
    dataset = pd.read_csv(CSV_PATH)
    features = dataset.loc[:, list(FEATURE_COLUMNS)]
    class_ids = {label: index for index, label in enumerate(CLASSES)}
    target = dataset["cooler_state"].map(class_ids).astype(int)
    groups = dataset["test_configuration"]
    development_rows, _ = split_holdout(features, target, groups)

    validation = dataset.iloc[development_rows][
        ["cycle_id", "test_configuration"]
    ].copy()
    validation["actual"] = target.iloc[development_rows]
    validation["prediction"] = cross_val_predict(
        create_classifier(),
        features.iloc[development_rows],
        target.iloc[development_rows],
        groups=groups.iloc[development_rows],
        cv=GroupKFold(n_splits=5),
    )

    critical_class = class_ids["CRITICAL"]
    immediate = delayed = undetected = 0
    for _, sequence in critical_sequences(validation, critical_class):
        first = sequence["cycle_id"].iloc[0]
        last = sequence["cycle_id"].iloc[-1]
        configuration = sequence["test_configuration"].iloc[0]
        context = f"Configuration {configuration}, cycles {first}-{last}"
        alerts = sequence.loc[sequence["prediction"] == critical_class, "cycle_id"]
        if alerts.empty:
            undetected += 1
            print(f"{context}: no critical prediction")
        else:
            delay = alerts.iloc[0] - first
            if delay == 0:
                immediate += 1
            else:
                delayed += 1
                print(
                    f"{context}: first alert at cycle {alerts.iloc[0]}, "
                    f"{delay} cycles after the first recorded critical cycle"
                )

    blocks = dataset.sort_values("cycle_id")
    label_changes = blocks.loc[
        blocks["cooler_state"].ne(blocks["cooler_state"].shift()),
        ["cycle_id", "cooler_state"],
    ]
    configuration_count = validation["test_configuration"].nunique()
    print(f"Validation: {len(validation)} cycles, {configuration_count} configurations")
    print(
        f"Critical sequences: {immediate + delayed + undetected} "
        f"| First-cycle alerts: {immediate} | Later alerts: {delayed} "
        f"| No alerts: {undetected}"
    )
    print("First recorded label and subsequent changes in source order:")
    print(label_changes.to_string(index=False))


if __name__ == "__main__":
    main()
