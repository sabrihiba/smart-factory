from langchain_core.tools import tool

from agents.coordinator.industrial_context import IndustrialContext
from shared.enums import MachineStatus, Severity


def create_industrial_tools(context: IndustrialContext):

    @tool
    def get_machine_status(machine_id: str) -> dict:
        """Retrieve the operational status of a machine by its ID."""

        for machine in context.machines:
            if machine.machine_id == machine_id:
                return machine.model_dump(mode="json")

        return {
            "error": "Machine not found.",
            "machine_id": machine_id,
        }

    @tool
    def get_sensor_readings(machine_id: str) -> list[dict]:
        """Retrieve available sensor readings for a specific machine."""

        return [
            reading.model_dump(mode="json")
            for reading in context.sensor_readings
            if reading.machine_id == machine_id
        ]

    @tool
    def get_available_machines() -> list[dict]:
        """Retrieve available machines without a known critical anomaly."""

        return [
            machine.model_dump(mode="json")
            for machine in context.machines
            if machine.status == MachineStatus.AVAILABLE
            and machine.severity != Severity.CRITICAL
        ]

    @tool
    def get_compatible_machines(operation_type: str) -> list[dict]:
        """Retrieve available machines compatible with an operation."""

        return [
            machine.model_dump(mode="json")
            for machine in context.machines
            if operation_type in machine.compatible_operations
            and machine.status == MachineStatus.AVAILABLE
            and machine.severity != Severity.CRITICAL
        ]

    @tool
    def get_current_schedule() -> dict:
        """Retrieve the current production schedule."""

        return context.current_schedule.model_dump(mode="json")

    return [
        get_machine_status,
        get_sensor_readings,
        get_available_machines,
        get_compatible_machines,
        get_current_schedule,
    ]
