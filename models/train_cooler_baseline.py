import numpy as np
import pandas as pd
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import GroupShuffleSplit
from xgboost import XGBClassifier

from models.cooler_dataset import CSV_PATH, FEATURE_COLUMNS

MODEL_PATH = CSV_PATH.parents[2] / "models" / "artifacts" / "cooler_xgboost.json"
CLASSES = ("NORMAL", "WARNING", "CRITICAL")
SEED = 42


def split_holdout(features, target, groups):
    # Reserve approximately one fifth of the distinct configurations.
    splitter = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=SEED)
    train_rows, test_rows = next(splitter.split(features, target, groups))
    if not set(groups.iloc[train_rows]).isdisjoint(groups.iloc[test_rows]):
        raise ValueError("Training and test sets share experimental configurations.")
    return train_rows, test_rows


def create_classifier(device="cpu"):
    return XGBClassifier(
        objective="multi:softprob",
        eval_metric="mlogloss",
        n_estimators=100,
        max_depth=3,
        learning_rate=0.1,
        tree_method="hist",
        device=device,
        n_jobs=2,
        random_state=SEED,
    )


def main():
    dataset = pd.read_csv(CSV_PATH)
    features = dataset.loc[:, list(FEATURE_COLUMNS)]
    class_ids = {name: index for index, name in enumerate(CLASSES)}
    target = dataset["cooler_state"].map(class_ids).astype(int)
    groups = dataset["test_configuration"]
    train_rows, test_rows = split_holdout(features, target, groups)

    model = create_classifier()
    model.fit(features.iloc[train_rows], target.iloc[train_rows])
    test_target = target.iloc[test_rows]
    test_features = features.iloc[test_rows]
    predictions = model.predict(test_features)
    train_group_count = groups.iloc[train_rows].nunique()
    print(f"Training: {len(train_rows)} cycles, {train_group_count} groups")
    print(
        f"Test:     {len(test_rows)} cycles, {groups.iloc[test_rows].nunique()} groups"
    )
    print(
        classification_report(test_target, predictions, target_names=CLASSES, digits=3)
    )
    print("Confusion matrix (rows: actual class, columns: predicted class)")
    matrix = confusion_matrix(test_target, predictions, labels=range(len(CLASSES)))
    print(pd.DataFrame(matrix, index=CLASSES, columns=CLASSES).to_string())

    MODEL_PATH.parent.mkdir(exist_ok=True)
    model.get_booster().set_attr(cooler_classes=",".join(CLASSES))
    model.save_model(MODEL_PATH)
    reloaded = XGBClassifier()
    reloaded.load_model(MODEL_PATH)
    np.testing.assert_array_equal(reloaded.predict(test_features), predictions)
    print(f"Model saved and verified: {MODEL_PATH}")


if __name__ == "__main__":
    main()
