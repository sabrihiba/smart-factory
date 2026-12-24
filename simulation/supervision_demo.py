import argparse

import numpy as np
import pandas as pd
import simpy

from agents.coordinator.reactive_agent import ReactiveCoordinatorAgent
from agents.supervision.cooler import CoolerSupervisionAgent
from models.cooler_dataset import CSV_PATH, SENSORS
from models.cooler_inference import CoolerPredictor
from models.train_cooler_baseline import split_holdout
from models.train_cooler_raw import load_raw_features
from shared.schemas import SensorReading
from simulation.fifo_demo import process_order

REPLAY_START_SECOND = 270
CYCLE_SECONDS = 60


def replay_and_report(env, samples, predictor):
    offsets = np.cumsum(list(SENSORS.values()))[:-1]
    signals = [part.reshape(CYCLE_SECONDS, -1) for part in np.split(samples, offsets)]
    received = [np.empty_like(signal) for signal in signals]

    yield env.timeout(REPLAY_START_SECOND / 60 - env.now)
    print("04:30 | Sensor replay starts")
    for index in range(CYCLE_SECONDS):
        end_second = REPLAY_START_SECOND + index + 1
        yield env.timeout(end_second / 60 - env.now)
        for buffer, signal in zip(received, signals, strict=True):
            buffer[index] = signal[index]

    cycle = np.concatenate([buffer.ravel() for buffer in received])
    reading = SensorReading(
        machine_id="M1",
        temperature=float(received[0][-1, -1]),
        pressure=float(received[1][-1, -1]),
        vibration=float(received[2][-1, -1]),
    )

    def resolve_cycle(requested):
        if requested != reading:
            raise LookupError("No completed raw cycle for this machine and timestamp.")
        return cycle

    agent = CoolerSupervisionAgent(predictor, resolve_cycle)
    alert = agent.analyze(reading)
    decision = ReactiveCoordinatorAgent().handle_alert(alert)
    actions = ", ".join(action.action_type.value for action in decision.actions)
    print(
        f"05:30 | ML severity: {alert.severity.value} | Score: {alert.confidence:.1%}"
    )
    print(f"05:30 | Proposed actions: {actions} | Status: {decision.status.value}")
    print(alert.model_dump_json())
    return alert


def main():
    parser = argparse.ArgumentParser(description="Replay a held-out cycle in SimPy.")
    parser.add_argument("--cycle", type=int, default=304)
    args = parser.parse_args()

    dataset = pd.read_csv(CSV_PATH)
    _, test_rows = split_holdout(
        dataset[["cycle_id"]], dataset["cooler_state"], dataset["test_configuration"]
    )
    test_cycles = dataset.iloc[test_rows].set_index("cycle_id")
    if args.cycle not in test_cycles.index:
        parser.error(f"Cycle {args.cycle} is not in the held-out configurations.")

    samples = load_raw_features(np.array([args.cycle]))[0]
    env = simpy.Environment()
    machine = simpy.Resource(env, capacity=1)
    orders = {}
    env.process(process_order(env, machine, "A", arrival=0, duration=5, results=orders))
    env.process(process_order(env, machine, "B", arrival=2, duration=5, results=orders))
    alert = env.process(replay_and_report(env, samples, CoolerPredictor()))
    env.run()
    reference = test_cycles.at[args.cycle, "cooler_state"]
    print(f"Dataset label: {reference} | Prediction: {alert.value.severity.name}")


if __name__ == "__main__":
    main()
