from collections import Counter
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd

DATA_ROOT = Path(__file__).resolve().parents[1] / "data"
DATA_DIR = DATA_ROOT / "raw"
CSV_PATH = DATA_ROOT / "processed" / "cooler_features.csv"
CYCLE_COUNT = 2205
SENSORS = {"TS1": 60, "PS1": 6000, "VS1": 60}
COOLER_CLASSES = {100: "NORMAL", 20: "WARNING", 3: "CRITICAL"}
FEATURE_COLUMNS = tuple(
    f"{sensor.lower()}_{statistic}"
    for sensor in SENSORS
    for statistic in ("mean", "max")
)


def load_sensor(data_dir, name, sample_count):
    samples = np.loadtxt(data_dir / f"{name}.txt", delimiter="\t", ndmin=2)
    if samples.shape != (CYCLE_COUNT, sample_count):
        raise ValueError(f"Unexpected shape for {name}: {samples.shape}.")
    if not np.isfinite(samples).all():
        raise ValueError(f"{name} contains missing or non-finite measurements.")
    return samples


def print_sensor_audit(name, samples):
    lower, median, upper = np.quantile(samples, [0.01, 0.50, 0.99])
    print(
        f"{name}: min={samples.min():.3f}, P1={lower:.3f}, "
        f"median={median:.3f}, P99={upper:.3f}, max={samples.max():.3f}"
    )

    # A large change between adjacent readings is a candidate for inspection.
    changes = np.abs(np.diff(samples, axis=1))
    cycle, index = np.unravel_index(changes.argmax(), changes.shape)
    first = max(0, index - 1)
    last = min(samples.shape[1], index + 4)
    print(
        f"  Largest adjacent change: {changes[cycle, index]:.3f}, "
        f"cycle {cycle + 1}, samples {index + 1}-{index + 2}. "
        f"Nearby values: {np.round(samples[cycle, first:last], 3).tolist()}"
    )


def build_dataset(data_dir):
    profile = np.loadtxt(data_dir / "profile.txt", delimiter="\t", dtype=int, ndmin=2)
    if profile.shape != (CYCLE_COUNT, 5):
        raise ValueError(f"Unexpected shape for profile.txt: {profile.shape}.")

    frame = pd.DataFrame({"cycle_id": np.arange(1, CYCLE_COUNT + 1)})
    cycle_digests = [sha256() for _ in range(CYCLE_COUNT)]
    for name, sample_count in SENSORS.items():
        samples = load_sensor(data_dir, name, sample_count)
        print_sensor_audit(name, samples)
        frame[f"{name.lower()}_mean"] = samples.mean(axis=1)
        frame[f"{name.lower()}_max"] = samples.max(axis=1)
        for digest, row in zip(cycle_digests, samples, strict=True):
            digest.update(row.tobytes())

    digests = [digest.digest() for digest in cycle_digests]
    duplicates = sum(count - 1 for count in Counter(digests).values())
    print(f"Exact duplicate cycles across the three sensors: {duplicates}")
    if duplicates:
        raise ValueError("Review duplicate cycles before splitting the dataset.")

    # Group by the other components' test settings. This is split metadata.
    frame["test_configuration"] = [
        f"{valve}|{pump}|{accumulator}" for valve, pump, accumulator in profile[:, 1:4]
    ]
    frame["cooler_state"] = [COOLER_CLASSES[value] for value in profile[:, 0]]
    return frame


def main():
    frame = build_dataset(DATA_DIR)
    frame.to_csv(CSV_PATH, index=False)
    print(f"CSV: {CSV_PATH}")
    print(frame["cooler_state"].value_counts().to_string())


if __name__ == "__main__":
    main()
