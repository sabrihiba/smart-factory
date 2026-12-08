from datetime import datetime, timezone

from pydantic import BaseModel, Field


class SensorReading(BaseModel):
    machine_id: str = Field(min_length=1)

    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    temperature: float | None = None

    vibration: float | None = Field(default=None, ge=0)

    pressure: float | None = Field(default=None, ge=0)

    rpm: float | None = Field(default=None, ge=0)

    current: float | None = Field(default=None, ge=0)

    torque: float | None = None
