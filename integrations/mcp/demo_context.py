from agents.coordinator.industrial_context import IndustrialContext
from shared.enums import MachineStatus, Severity
from shared.schemas import (
    Machine,
    ProductionSchedule,
    SensorReading,
)


def create_demo_context() -> IndustrialContext:
    return IndustrialContext(
        machines=[
            Machine(
                machine_id="M1",
                name="Cutting Machine",
                station="cutting",
                status=MachineStatus.AVAILABLE,
                severity=Severity.NORMAL,
                compatible_operations=["cutting"],
                capacity=100,
            ),
            Machine(
                machine_id="M2",
                name="Machining Machine A",
                station="machining",
                status=MachineStatus.UNAVAILABLE,
                severity=Severity.CRITICAL,
                compatible_operations=["machining"],
                capacity=120,
            ),
            Machine(
                machine_id="M3",
                name="Machining Machine B",
                station="machining",
                status=MachineStatus.AVAILABLE,
                severity=Severity.NORMAL,
                compatible_operations=["machining"],
                capacity=110,
            ),
            Machine(
                machine_id="M4",
                name="Assembly Machine",
                station="assembly",
                status=MachineStatus.BUSY,
                severity=Severity.NORMAL,
                compatible_operations=["assembly"],
                capacity=90,
            ),
        ],
        sensor_readings=[
            SensorReading(
                machine_id="M2",
                temperature=98.0,
                vibration=7.8,
                rpm=1500,
            )
        ],
        current_schedule=ProductionSchedule(
            schedule_id="SCH-001",
            assignments=[],
        ),
    )
