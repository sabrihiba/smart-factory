from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import FastAPI, Request
from numpy import finfo, float32
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from agents.supervision.cooler import CoolerSupervisionAgent
from models.cooler_dataset import SENSORS
from models.cooler_inference import CoolerPredictor
from shared.schemas import AnomalyAlert, SensorReading

MAX_SENSOR_VALUE = float(finfo(float32).max)
SensorValue = Annotated[
    float, Field(strict=True, ge=-MAX_SENSOR_VALUE, le=MAX_SENSOR_VALUE)
]
MachineId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
PredictionLabel = Literal["NORMAL", "WARNING", "CRITICAL"]


class RawCycle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cycle_id: int | None = Field(default=None, gt=0)
    ts1: list[SensorValue] = Field(min_length=SENSORS["TS1"], max_length=SENSORS["TS1"])
    ps1: list[SensorValue] = Field(min_length=SENSORS["PS1"], max_length=SENSORS["PS1"])
    vs1: list[SensorValue] = Field(min_length=SENSORS["VS1"], max_length=SENSORS["VS1"])

    def measurements(self) -> list[float]:
        return self.ts1 + self.ps1 + self.vs1


class PredictionRequest(RawCycle):
    machine_id: MachineId


class AlertRequest(RawCycle):
    reading: SensorReading


class PredictionResponse(BaseModel):
    machine_id: str
    cycle_id: int | None
    severity: PredictionLabel
    confidence: float
    probabilities: dict[str, float]
    model_version: str


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.predictor = CoolerPredictor()
    yield


app = FastAPI(title="Smart Factory ML Inference", lifespan=lifespan)


@app.get("/health")
def health(request: Request):
    return {
        "status": "ready",
        "model_version": request.app.state.predictor.model_version,
    }


@app.post("/predict", response_model=PredictionResponse)
def predict(cycle: PredictionRequest, request: Request):
    prediction = request.app.state.predictor.predict(cycle.measurements())
    return PredictionResponse(
        machine_id=cycle.machine_id,
        cycle_id=cycle.cycle_id,
        severity=prediction.severity,
        confidence=prediction.confidence,
        probabilities=prediction.probabilities,
        model_version=prediction.model_version,
    )


@app.post("/analyze", response_model=AnomalyAlert)
def analyze(cycle: AlertRequest, request: Request):
    agent = CoolerSupervisionAgent(
        request.app.state.predictor, lambda _: cycle.measurements()
    )
    return agent.analyze(cycle.reading)
