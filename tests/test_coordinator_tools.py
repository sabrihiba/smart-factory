import pytest

from agents.coordinator.industrial_context import IndustrialContext
from agents.coordinator.tools import create_industrial_tools
from shared.enums import MachineStatus, Severity
from shared.schemas import (
    Machine,
    ProductionSchedule,
    SensorReading,
)


@pytest.fixture
def tools():

    context = IndustrialContext(
        machines=[
            Machine(
                machine_id="M2",
                name="Machine 2",
                station="machining",
                status=MachineStatus.UNAVAILABLE,
                severity=Severity.CRITICAL,
                capacity=100,
                compatible_operations=["machining"],
            ),
            Machine(
                machine_id="M3",
                name="Machine 3",
                station="machining",
                status=MachineStatus.AVAILABLE,
                severity=Severity.NORMAL,
                capacity=100,
                compatible_operations=["machining"],
            ),
        ],
        sensor_readings=[
            SensorReading(
                machine_id="M2",
                temperature=98.0,
                vibration=7.8,
            )
        ],
        current_schedule=ProductionSchedule(schedule_id="SCH-001"),
    )

    return {tool.name: tool for tool in create_industrial_tools(context)}


def test_get_machine_status(tools):

    result = tools["get_machine_status"].invoke({"machine_id": "M2"})

    assert result["machine_id"] == "M2"
    assert result["severity"] == "critical"


def test_unknown_machine(tools):

    result = tools["get_machine_status"].invoke({"machine_id": "UNKNOWN"})

    assert "error" in result


def test_get_sensor_readings(tools):

    result = tools["get_sensor_readings"].invoke({"machine_id": "M2"})

    assert len(result) == 1
    assert result[0]["temperature"] == 98.0


def test_get_available_machines(tools):

    result = tools["get_available_machines"].invoke({})

    assert len(result) == 1
    assert result[0]["machine_id"] == "M3"


def test_get_compatible_machines(tools):

    result = tools["get_compatible_machines"].invoke({"operation_type": "machining"})

    assert len(result) == 1
    assert result[0]["machine_id"] == "M3"


def test_incompatible_operation(tools):

    result = tools["get_compatible_machines"].invoke({"operation_type": "assembly"})

    assert result == []


def test_get_current_schedule(tools):

    result = tools["get_current_schedule"].invoke({})

    assert result["schedule_id"] == "SCH-001"
