import json
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from typing import Protocol

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from shared.schemas import (
    Machine,
    ProductionOperation,
    ProductionOrder,
    ProductionSchedule,
    SensorReading,
)


@dataclass
class IndustrialContext:
    machines: list[Machine]
    sensor_readings: list[SensorReading]
    current_schedule: ProductionSchedule


class ContextConsistencyError(ValueError):
    """The industrial context cannot safely be used for this analysis."""


class ContextStamp(BaseModel):
    model_config = ConfigDict(frozen=True)

    revision: str = Field(pattern="^[a-f0-9]{64}$")
    captured_at: AwareDatetime

    def require_fresh(self, max_age_seconds: float) -> None:
        age = (datetime.now(timezone.utc) - self.captured_at).total_seconds()
        if not 0 <= age <= max_age_seconds:
            raise ContextConsistencyError(
                "Industrial context is outside its freshness window."
            )


class IndustrialSnapshot(BaseModel):
    """Versioned input to the coordinator and the MCP read-only tools."""

    model_config = ConfigDict(frozen=True)

    machines: list[Machine]
    sensor_readings: list[SensorReading]
    orders: list[ProductionOrder]
    operations: list[ProductionOperation]
    current_schedule: ProductionSchedule
    captured_at: AwareDatetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    @property
    def stamp(self) -> ContextStamp:
        payload = self.model_dump(mode="json", exclude={"captured_at"})
        document = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return ContextStamp(
            revision=sha256(document.encode("utf-8")).hexdigest(),
            captured_at=self.captured_at,
        )

    def tool_context(self) -> IndustrialContext:
        return IndustrialContext(
            machines=self.machines,
            sensor_readings=self.sensor_readings,
            current_schedule=self.current_schedule,
        )


class IndustrialContextProvider(Protocol):
    """Read a coherent snapshot supplied by a simulation data source."""

    def snapshot(self) -> IndustrialSnapshot: ...


class InMemoryContextProvider:
    """A development provider with one snapshot and defensive copies."""

    def __init__(self, snapshot: IndustrialSnapshot):
        self._snapshot = snapshot.model_copy(deep=True)

    def snapshot(self) -> IndustrialSnapshot:
        return self._snapshot.model_copy(deep=True)
