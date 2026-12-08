from pydantic import BaseModel, Field

from shared.enums import MachineStatus, Severity


class Machine(BaseModel):
    machine_id: str = Field(min_length=1)

    name: str = Field(min_length=1)

    station: str = Field(min_length=1)

    status: MachineStatus = MachineStatus.AVAILABLE

    severity: Severity | None = None

    compatible_operations: list[str] = Field(default_factory=list)

    capacity: float = Field(gt=0)

    speed_factor: float = Field(default=1.0, ge=0, le=1)

    workload: float = Field(default=0, ge=0, le=100)
