from datetime import datetime, timedelta, timezone

from agents.coordinator.industrial_context import (
    IndustrialContext,
    IndustrialSnapshot,
    InMemoryContextProvider,
)
from shared.enums import MachineStatus, Severity
from shared.schemas import (
    Machine,
    ProductionOperation,
    ProductionOrder,
    ProductionSchedule,
    ScheduleAssignment,
    SensorReading,
)

DEMO_TIME = datetime(2026, 1, 1, tzinfo=timezone.utc)


def create_demo_provider(
    severity: Severity = Severity.CRITICAL,
) -> InMemoryContextProvider:
    """Build the shared demonstration scenario for MCP and LangGraph."""
    status, temperature, vibration = {
        Severity.NORMAL: (MachineStatus.BUSY, 45.0, 1.2),
        Severity.WARNING: (MachineStatus.DEGRADED, 72.0, 3.5),
        Severity.CRITICAL: (MachineStatus.UNAVAILABLE, 98.0, 7.8),
    }[severity]

    snapshot = IndustrialSnapshot(
        machines=[
            Machine(
                machine_id="M1",
                name="Cutting Machine",
                station="cutting",
                severity=Severity.NORMAL,
                compatible_operations=["cutting"],
                capacity=100,
            ),
            Machine(
                machine_id="M2",
                name="Machining Machine A",
                station="machining",
                status=status,
                severity=severity,
                compatible_operations=["machining"],
                capacity=120,
            ),
            Machine(
                machine_id="M3",
                name="Machining Machine B",
                station="machining",
                severity=Severity.NORMAL,
                compatible_operations=["machining"],
                capacity=110,
            ),
            Machine(
                machine_id="M4",
                name="Machining Machine C",
                station="machining",
                severity=Severity.NORMAL,
                compatible_operations=["machining"],
                capacity=140,
            ),
        ],
        sensor_readings=[
            SensorReading(
                machine_id="M2",
                timestamp=DEMO_TIME,
                temperature=temperature,
                vibration=vibration,
                rpm=1500,
            )
        ],
        orders=[
            ProductionOrder(
                order_id="ORD-001",
                product_type="product_a",
                quantity=50,
                deadline=DEMO_TIME + timedelta(hours=4),
            )
        ],
        operations=[
            ProductionOperation(
                operation_id="OP-001",
                order_id="ORD-001",
                operation_type="machining",
                sequence=1,
                duration_minutes=60,
                compatible_machine_ids=["M2", "M3", "M4"],
            )
        ],
        current_schedule=ProductionSchedule(
            schedule_id="SCH-001",
            assignments=[
                ScheduleAssignment(
                    operation_id="OP-001",
                    order_id="ORD-001",
                    machine_id="M2",
                    start_time=DEMO_TIME,
                    end_time=DEMO_TIME + timedelta(minutes=60),
                )
            ],
        ),
    )
    return InMemoryContextProvider(snapshot)


def create_demo_context() -> IndustrialContext:
    return create_demo_provider().snapshot().tool_context()
