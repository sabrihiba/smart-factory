from dataclasses import dataclass

from shared.schemas import (
    Machine,
    ProductionSchedule,
    SensorReading,
)


@dataclass
class IndustrialContext:
    machines: list[Machine]
    sensor_readings: list[SensorReading]
    current_schedule: ProductionSchedule
