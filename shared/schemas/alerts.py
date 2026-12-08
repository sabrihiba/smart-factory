from datetime import datetime, timezone
from uuid import uuid4

from pydantic import BaseModel, Field

from shared.enums import Severity
from shared.schemas.sensors import SensorReading


class AnomalyAlert(BaseModel):
    alert_id: str = Field(default_factory=lambda: str(uuid4()))

    machine_id: str = Field(min_length=1)

    severity: Severity

    confidence: float = Field(ge=0, le=1)

    description: str = Field(min_length=1)

    sensor_reading: SensorReading

    model_version: str = Field(min_length=1)

    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
