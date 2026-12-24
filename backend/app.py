"""Application FastAPI locale du périmètre Zakaria."""

from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Histogram,
    generate_latest,
)

from backend.services import FactoryStore
from optimization.dynamic_replanner import replan_after_incident
from shared.schemas import (
    AnomalyAlert,
    Decision,
    Machine,
    NegotiationRequest,
    ProductionOperation,
    ProductionOrder,
    ProductionSchedule,
    Proposal,
)

API_REQUESTS = Counter(
    "smart_factory_api_requests_total",
    "Nombre de requêtes API locales.",
    ["endpoint"],
)
CALCULATIONS = Histogram(
    "smart_factory_optimization_seconds",
    "Durée des calculs d'optimisation locaux.",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    del app
    yield


app = FastAPI(
    title="Smart Factory — Zakaria API",
    version="0.1.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

store = FactoryStore()


class ConnectionManager:
    """Gère les connexions WebSocket locales du tableau de bord."""

    def __init__(self):
        self.active: list[WebSocket] = []

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active.append(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.active:
            self.active.remove(websocket)

    async def broadcast(self, message: dict[str, Any]) -> None:
        for websocket in list(self.active):
            try:
                await websocket.send_json(message)
            except RuntimeError:
                self.disconnect(websocket)


connections = ConnectionManager()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "mode": "local"}


@app.get("/metrics")
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/api/machines")
def list_machines() -> list[Machine]:
    API_REQUESTS.labels(endpoint="machines").inc()
    return store.list_machines()


@app.post("/api/machines", response_model=Machine)
def create_machine(machine: Machine) -> Machine:
    API_REQUESTS.labels(endpoint="machines").inc()
    return store.add_machine(machine)


@app.get("/api/orders")
def list_orders() -> list[ProductionOrder]:
    API_REQUESTS.labels(endpoint="orders").inc()
    return store.list_orders()


@app.post("/api/orders", response_model=ProductionOrder)
def create_order(order: ProductionOrder) -> ProductionOrder:
    API_REQUESTS.labels(endpoint="orders").inc()
    return store.add_order(order)


@app.get("/api/operations")
def list_operations() -> list[ProductionOperation]:
    API_REQUESTS.labels(endpoint="operations").inc()
    return store.list_operations()


@app.post("/api/operations", response_model=ProductionOperation)
def create_operation(operation: ProductionOperation) -> ProductionOperation:
    API_REQUESTS.labels(endpoint="operations").inc()
    return store.add_operation(operation)


@app.get("/api/schedules")
def list_schedules() -> list[ProductionSchedule]:
    API_REQUESTS.labels(endpoint="schedules").inc()
    return store.list_schedules()


@app.post("/api/schedules/optimize", response_model=ProductionSchedule)
@CALCULATIONS.time()
def optimize_schedule(payload: dict[str, Any]) -> ProductionSchedule:
    API_REQUESTS.labels(endpoint="schedule-optimize").inc()
    schedule = store.optimize(
        start_time=payload["start_time"],
    )
    return schedule


@app.post("/api/incidents/replan", response_model=ProductionSchedule)
@CALCULATIONS.time()
def replan(payload: dict[str, Any]) -> ProductionSchedule:
    API_REQUESTS.labels(endpoint="incident-replan").inc()
    schedule = replan_after_incident(
        orders=store.list_orders(),
        operations=store.list_operations(),
        machines=store.list_machines(),
        current_schedule=store.require_current_schedule(),
        incident_machine_id=payload["incident_machine_id"],
        completed_operation_ids=set(payload.get("completed_operation_ids", [])),
        now=datetime.fromisoformat(payload["now"]),
    )
    store.set_current_schedule(schedule)
    return schedule


@app.post("/api/negotiations/requests", response_model=NegotiationRequest)
def create_request(request: NegotiationRequest) -> NegotiationRequest:
    API_REQUESTS.labels(endpoint="negotiation-request").inc()
    return store.add_negotiation_request(request)


@app.get("/api/anomalies")
def list_anomalies() -> list[AnomalyAlert]:
    API_REQUESTS.labels(endpoint="anomalies").inc()
    return store.list_alerts()


@app.post("/api/anomalies", response_model=AnomalyAlert)
def create_anomaly(alert: AnomalyAlert) -> AnomalyAlert:
    API_REQUESTS.labels(endpoint="anomalies").inc()
    return store.add_alert(alert)


@app.get("/api/proposals")
def list_proposals() -> list[Proposal]:
    API_REQUESTS.labels(endpoint="proposals").inc()
    return store.list_proposals()


@app.post("/api/proposals", response_model=Proposal)
def create_proposal(proposal: Proposal) -> Proposal:
    API_REQUESTS.labels(endpoint="proposals").inc()
    return store.add_proposal(proposal)


@app.get("/api/decisions")
def list_decisions() -> list[Decision]:
    API_REQUESTS.labels(endpoint="decisions").inc()
    return store.list_decisions()


@app.post("/api/decisions", response_model=Decision)
def create_decision(decision: Decision) -> Decision:
    API_REQUESTS.labels(endpoint="decisions").inc()
    return store.add_decision(decision)


@app.websocket("/ws/events")
async def events(websocket: WebSocket) -> None:
    await connections.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        connections.disconnect(websocket)
