"""Application FastAPI locale et configurable du périmètre Zakaria."""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from pydantic import BaseModel, Field, field_validator

from backend.approved import ApprovedWorkflowBridge, PublishApprovedRequest
from backend.config import BackendSettings
from backend.services import (
    EntityNotFoundError,
    FactoryStore,
    ScheduleConflictError,
    ScheduleNotFoundError,
    SQLAlchemyFactoryStore,
    StoreIntegrityError,
)
from optimization.dynamic_replanner import replan_after_incident
from optimization.scheduler import (
    InfeasibleScheduleError,
    ScheduleSolverError,
    ScheduleSolverLimitError,
)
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

logger = logging.getLogger(__name__)

API_REQUESTS = Counter(
    "smart_factory_api_requests_total",
    "Nombre de requêtes API locales.",
    ["endpoint"],
)
API_REQUEST_DURATION = Histogram(
    "smart_factory_http_request_duration_seconds",
    "Durée des requêtes HTTP API.",
    ["method", "path"],
)
API_ERRORS = Counter(
    "smart_factory_api_errors_total",
    "Nombre de réponses HTTP en erreur.",
    ["endpoint", "status_code"],
)
CALCULATIONS = Histogram(
    "smart_factory_optimization_seconds",
    "Durée des calculs d'optimisation locaux.",
)
OPTIMIZATIONS = Counter(
    "smart_factory_optimizations_total",
    "Nombre d'exécutions d'optimisation CP-SAT.",
    ["result"],
)
REPLANNINGS = Counter(
    "smart_factory_replannings_total",
    "Nombre de replanifications dynamiques.",
    ["result"],
)
ANOMALIES = Counter(
    "smart_factory_anomalies_total",
    "Nombre d'alertes d'anomalie enregistrées.",
    ["severity"],
)
WS_ACTIVE_CONNECTIONS = Gauge(
    "smart_factory_ws_active_connections",
    "Nombre de connexions WebSocket actives.",
)


def _require_aware_datetime(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("La date doit inclure un fuseau horaire (ex. Z ou +00:00).")
    return value.astimezone(timezone.utc)


class OptimizeScheduleRequest(BaseModel):
    start_time: datetime

    @field_validator("start_time")
    @classmethod
    def validate_start_time(cls, value: datetime) -> datetime:
        return _require_aware_datetime(value)


class ReplanScheduleRequest(BaseModel):
    incident_machine_id: str = Field(min_length=1)
    completed_operation_ids: list[str] = Field(default_factory=list)
    now: datetime

    @field_validator("now")
    @classmethod
    def validate_now(cls, value: datetime) -> datetime:
        return _require_aware_datetime(value)

    @field_validator("completed_operation_ids")
    @classmethod
    def validate_completed_ids(cls, value: list[str]) -> list[str]:
        if any(not item.strip() for item in value):
            raise ValueError(
                "Les identifiants d'opérations terminées ne doivent pas être vides."
            )
        return value


class ConnectionManager:
    """Gère les connexions WebSocket locales du tableau de bord."""

    def __init__(self):
        self.active: list[WebSocket] = []

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active.append(websocket)
        WS_ACTIVE_CONNECTIONS.set(len(self.active))

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.active:
            self.active.remove(websocket)
            WS_ACTIVE_CONNECTIONS.set(len(self.active))

    async def broadcast(self, message: dict[str, Any]) -> None:
        for websocket in list(self.active):
            try:
                await websocket.send_json(message)
            except Exception:
                self.disconnect(websocket)


settings = BackendSettings.from_env()
store: FactoryStore | SQLAlchemyFactoryStore = SQLAlchemyFactoryStore(
    database_url=settings.database_url,
    schema=settings.database_schema,
)
connections = ConnectionManager()


@asynccontextmanager
async def lifespan(app: FastAPI):
    del app
    try:
        yield
    finally:
        store.close()


app = FastAPI(
    title="Smart Factory — Zakaria API",
    version="0.2.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def track_http_metrics(request: Request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    duration = time.perf_counter() - started
    route = request.scope.get("route")
    path_label = route.path if route is not None else "unmatched"
    if path_label != "/metrics":
        API_REQUEST_DURATION.labels(
            method=request.method,
            path=path_label,
        ).observe(duration)
        if response.status_code >= 400:
            API_ERRORS.labels(
                endpoint=path_label,
                status_code=str(response.status_code),
            ).inc()
    return response


@app.exception_handler(Exception)
async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Erreur interne non gérée sur %s", request.url.path, exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "Erreur interne du serveur."},
    )


async def _publish_event(event: str, data: dict[str, Any]) -> None:
    await connections.broadcast(
        {
            "event": event,
            "data": data,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    )


def _raise_http(endpoint: str, status_code: int, detail: str, exc: Exception) -> None:
    del endpoint
    raise HTTPException(status_code=status_code, detail=detail) from exc


@app.get("/health")
def health() -> dict[str, str]:
    backend_kind = (
        "sqlalchemy" if isinstance(store, SQLAlchemyFactoryStore) else "memory"
    )
    return {"status": "ok", "mode": "local", "storage": backend_kind}


@app.get("/metrics")
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/api/machines")
def list_machines() -> list[Machine]:
    API_REQUESTS.labels(endpoint="machines").inc()
    return store.list_machines()


@app.get("/api/machines/{machine_id}", response_model=Machine)
def get_machine(machine_id: str) -> Machine:
    API_REQUESTS.labels(endpoint="machines").inc()
    try:
        return store.get_machine(machine_id)
    except EntityNotFoundError as exc:
        _raise_http("machines", 404, str(exc), exc)


@app.post("/api/machines", response_model=Machine)
async def create_machine(machine: Machine) -> Machine:
    API_REQUESTS.labels(endpoint="machines").inc()
    try:
        saved = store.add_machine(machine)
    except StoreIntegrityError as exc:
        logger.exception("Erreur de persistance machine", exc_info=exc)
        _raise_http("machines", 500, "Erreur interne de persistance.", exc)
    await _publish_event("machine_updated", saved.model_dump(mode="json"))
    return saved


@app.get("/api/orders")
def list_orders() -> list[ProductionOrder]:
    API_REQUESTS.labels(endpoint="orders").inc()
    return store.list_orders()


@app.post("/api/orders", response_model=ProductionOrder)
async def create_order(order: ProductionOrder) -> ProductionOrder:
    API_REQUESTS.labels(endpoint="orders").inc()
    try:
        saved = store.add_order(order)
    except StoreIntegrityError as exc:
        logger.exception("Erreur de persistance commande", exc_info=exc)
        _raise_http("orders", 500, "Erreur interne de persistance.", exc)
    await _publish_event("order_created", saved.model_dump(mode="json"))
    return saved


@app.get("/api/operations")
def list_operations() -> list[ProductionOperation]:
    API_REQUESTS.labels(endpoint="operations").inc()
    return store.list_operations()


@app.post("/api/operations", response_model=ProductionOperation)
async def create_operation(operation: ProductionOperation) -> ProductionOperation:
    API_REQUESTS.labels(endpoint="operations").inc()
    try:
        saved = store.add_operation(operation)
    except EntityNotFoundError as exc:
        _raise_http("operations", 404, str(exc), exc)
    except StoreIntegrityError as exc:
        logger.exception("Erreur de persistance opération", exc_info=exc)
        _raise_http("operations", 500, "Erreur interne de persistance.", exc)
    await _publish_event("operation_created", saved.model_dump(mode="json"))
    return saved


@app.get("/api/schedules")
def list_schedules() -> list[ProductionSchedule]:
    API_REQUESTS.labels(endpoint="schedules").inc()
    return store.list_schedules()


@app.get("/api/schedules/current", response_model=ProductionSchedule)
def get_current_schedule() -> ProductionSchedule:
    API_REQUESTS.labels(endpoint="schedules").inc()
    try:
        return store.require_current_schedule()
    except ScheduleNotFoundError as exc:
        _raise_http("schedules", 404, str(exc), exc)


@app.post("/api/schedules/optimize", response_model=ProductionSchedule)
async def optimize_schedule(payload: OptimizeScheduleRequest) -> ProductionSchedule:
    API_REQUESTS.labels(endpoint="schedule-optimize").inc()
    try:
        with CALCULATIONS.time():
            schedule = store.optimize(start_time=payload.start_time.isoformat())
    except InfeasibleScheduleError as exc:
        OPTIMIZATIONS.labels(result="infeasible").inc()
        _raise_http("schedule-optimize", 409, str(exc), exc)
    except ScheduleSolverLimitError as exc:
        OPTIMIZATIONS.labels(result="limit").inc()
        _raise_http("schedule-optimize", 504, str(exc), exc)
    except (ScheduleSolverError, StoreIntegrityError) as exc:
        OPTIMIZATIONS.labels(result="error").inc()
        logger.exception("Erreur interne lors de l'optimisation", exc_info=exc)
        _raise_http(
            "schedule-optimize",
            500,
            "Erreur interne lors du calcul du planning.",
            exc,
        )
    except ValueError as exc:
        OPTIMIZATIONS.labels(result="error").inc()
        _raise_http("schedule-optimize", 400, str(exc), exc)

    OPTIMIZATIONS.labels(result="success").inc()
    await _publish_event("schedule_updated", schedule.model_dump(mode="json"))
    return schedule


@app.get("/api/schedules/current/version")
def get_current_schedule_version() -> dict[str, str | int]:
    if not isinstance(store, SQLAlchemyFactoryStore):
        raise HTTPException(status_code=503, detail="Persistance SQL requise.")
    try:
        return store.get_current_schedule_version()
    except ScheduleNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/schedules/approved", response_model=ProductionSchedule)
async def publish_approved_schedule(payload: PublishApprovedRequest, request: Request):
    """Publie une proposition issue d'un checkpoint LangGraph approuvé."""
    bridge: ApprovedWorkflowBridge | None = getattr(
        request.app.state, "approved_workflow_bridge", None
    )
    if bridge is None:
        raise HTTPException(status_code=503, detail="Orchestrateur non raccordé.")
    if not isinstance(store, SQLAlchemyFactoryStore):
        raise HTTPException(status_code=503, detail="Persistance SQL requise.")
    try:
        schedule, decision, alert, proposal = await bridge.candidate(payload)
        created = store.apply_approved_schedule(
            schedule,
            decision,
            alert_id=alert.alert_id,
            proposal_id=proposal.proposal_id,
            parent_schedule_id=payload.expected_schedule_id,
            expected_version=payload.expected_version,
        )
    except ScheduleConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (ValueError, PermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except StoreIntegrityError as exc:
        logger.exception("Échec de la publication du planning approuvé", exc_info=exc)
        raise HTTPException(status_code=500, detail="Erreur de persistance.") from exc
    if created:
        await _publish_event("schedule_updated", schedule.model_dump(mode="json"))
    return schedule


@app.post("/api/incidents/replan", response_model=ProductionSchedule)
async def replan(payload: ReplanScheduleRequest) -> ProductionSchedule:
    API_REQUESTS.labels(endpoint="incident-replan").inc()
    try:
        current_schedule = store.require_current_schedule()
    except ScheduleNotFoundError as exc:
        REPLANNINGS.labels(result="error").inc()
        _raise_http("incident-replan", 404, str(exc), exc)

    try:
        with CALCULATIONS.time():
            schedule = replan_after_incident(
                orders=store.list_orders(),
                operations=store.list_operations(),
                machines=store.list_machines(),
                current_schedule=current_schedule,
                incident_machine_id=payload.incident_machine_id,
                completed_operation_ids=set(payload.completed_operation_ids),
                now=payload.now,
            )
            previous_by_op = {a.operation_id: a for a in current_schedule.assignments}
            reassigned_count = sum(
                1
                for a in schedule.assignments
                if a.operation_id in previous_by_op
                and previous_by_op[a.operation_id].machine_id != a.machine_id
            )
            rescheduled_count = sum(
                1
                for a in schedule.assignments
                if a.operation_id in previous_by_op
                and previous_by_op[a.operation_id].machine_id == a.machine_id
                and (
                    previous_by_op[a.operation_id].start_time != a.start_time
                    or previous_by_op[a.operation_id].end_time != a.end_time
                )
            )
            store.set_current_schedule(
                schedule,
                reason="replan",
                audit_context={
                    "parent_schedule_id": current_schedule.schedule_id,
                    "incident_machine_id": payload.incident_machine_id,
                    "incident_time_utc": payload.now.astimezone(
                        timezone.utc
                    ).isoformat(),
                    "completed_operation_ids": sorted(
                        set(payload.completed_operation_ids)
                    ),
                    "simulated": True,
                    "reassigned_operations_count": reassigned_count,
                    "rescheduled_operations_count": rescheduled_count,
                },
            )
    except InfeasibleScheduleError as exc:
        REPLANNINGS.labels(result="infeasible").inc()
        _raise_http("incident-replan", 409, str(exc), exc)
    except ScheduleSolverLimitError as exc:
        REPLANNINGS.labels(result="limit").inc()
        _raise_http("incident-replan", 504, str(exc), exc)
    except (ScheduleSolverError, StoreIntegrityError) as exc:
        REPLANNINGS.labels(result="error").inc()
        logger.exception("Erreur interne lors de la replanification", exc_info=exc)
        _raise_http(
            "incident-replan",
            500,
            "Erreur interne lors de la replanification.",
            exc,
        )
    except ValueError as exc:
        REPLANNINGS.labels(result="error").inc()
        _raise_http("incident-replan", 400, str(exc), exc)

    REPLANNINGS.labels(result="success").inc()
    await _publish_event(
        "replanning_triggered",
        {
            "incident_machine_id": payload.incident_machine_id,
            "schedule": schedule.model_dump(mode="json"),
        },
    )
    return schedule


@app.get("/api/negotiations/requests")
def list_requests() -> list[NegotiationRequest]:
    API_REQUESTS.labels(endpoint="negotiation-request").inc()
    return store.list_negotiation_requests()


@app.post("/api/negotiations/requests", response_model=NegotiationRequest)
async def create_request(request: NegotiationRequest) -> NegotiationRequest:
    API_REQUESTS.labels(endpoint="negotiation-request").inc()
    try:
        saved = store.add_negotiation_request(request)
    except StoreIntegrityError as exc:
        logger.exception("Erreur de persistance requête négociation", exc_info=exc)
        _raise_http("negotiation-request", 500, "Erreur interne de persistance.", exc)
    await _publish_event("negotiation_requested", saved.model_dump(mode="json"))
    return saved


@app.get("/api/anomalies")
def list_anomalies() -> list[AnomalyAlert]:
    API_REQUESTS.labels(endpoint="anomalies").inc()
    return store.list_alerts()


@app.post("/api/anomalies", response_model=AnomalyAlert)
async def create_anomaly(alert: AnomalyAlert) -> AnomalyAlert:
    API_REQUESTS.labels(endpoint="anomalies").inc()
    try:
        saved = store.add_alert(alert)
    except StoreIntegrityError as exc:
        logger.exception("Erreur de persistance anomalie", exc_info=exc)
        _raise_http("anomalies", 500, "Erreur interne de persistance.", exc)
    ANOMALIES.labels(severity=saved.severity.value).inc()
    await _publish_event("anomaly_created", saved.model_dump(mode="json"))
    return saved


@app.get("/api/proposals")
def list_proposals() -> list[Proposal]:
    API_REQUESTS.labels(endpoint="proposals").inc()
    return store.list_proposals()


@app.post("/api/proposals", response_model=Proposal)
async def create_proposal(proposal: Proposal) -> Proposal:
    API_REQUESTS.labels(endpoint="proposals").inc()
    try:
        saved = store.add_proposal(proposal)
    except StoreIntegrityError as exc:
        logger.exception("Erreur de persistance proposition", exc_info=exc)
        _raise_http("proposals", 500, "Erreur interne de persistance.", exc)
    await _publish_event("proposal_created", saved.model_dump(mode="json"))
    return saved


@app.get("/api/decisions")
def list_decisions() -> list[Decision]:
    API_REQUESTS.labels(endpoint="decisions").inc()
    return store.list_decisions()


@app.post("/api/decisions", response_model=Decision)
async def create_decision(decision: Decision) -> Decision:
    API_REQUESTS.labels(endpoint="decisions").inc()
    try:
        saved = store.add_decision(decision)
    except StoreIntegrityError as exc:
        logger.exception("Erreur de persistance décision", exc_info=exc)
        _raise_http("decisions", 500, "Erreur interne de persistance.", exc)
    await _publish_event("decision_created", saved.model_dump(mode="json"))
    return saved


@app.get("/api/audit")
def list_audit() -> list[dict[str, Any]]:
    API_REQUESTS.labels(endpoint="audit").inc()
    return store.list_audit_entries()


@app.websocket("/ws/events")
async def events(websocket: WebSocket) -> None:
    await connections.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        connections.disconnect(websocket)
    except Exception:
        connections.disconnect(websocket)
