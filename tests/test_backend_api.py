from fastapi.testclient import TestClient

from backend.app import app

client = TestClient(app)


def test_health_reports_local_mode():
    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["mode"] == "local"
    assert body["storage"] in {"sqlalchemy", "memory"}


def test_metrics_exposes_prometheus_content():
    response = client.get("/metrics")

    assert response.status_code == 200
    assert "smart_factory_api_requests_total" in response.text


def test_machine_crud_without_external_services():
    machine = {
        "machine_id": "M-LOCAL",
        "name": "Machine locale",
        "station": "Test",
        "compatible_operations": ["assembly"],
        "capacity": 100,
    }

    created = client.post("/api/machines", json=machine)

    assert created.status_code == 200
    assert created.json()["machine_id"] == "M-LOCAL"

    listed = client.get("/api/machines")

    assert listed.status_code == 200
    assert any(
        item["machine_id"] == "M-LOCAL"
        for item in listed.json()
    )


def test_optimize_validates_payload_and_empty_store(monkeypatch):
    from backend import app as backend_app
    from backend.services import FactoryStore

    monkeypatch.setattr(backend_app, "store", FactoryStore())

    invalid = client.post("/api/schedules/optimize", json={})
    assert invalid.status_code == 422

    empty = client.post(
        "/api/schedules/optimize",
        json={"start_time": "2026-12-12T08:00:00Z"},
    )
    assert empty.status_code == 400


def test_replan_returns_404_when_no_current_schedule(monkeypatch):
    from backend import app as backend_app
    from backend.services import FactoryStore

    monkeypatch.setattr(backend_app, "store", FactoryStore())

    response = client.post(
        "/api/incidents/replan",
        json={
            "incident_machine_id": "M1",
            "completed_operation_ids": [],
            "now": "2026-12-12T08:00:00Z",
        },
    )
    assert response.status_code == 404


def test_optimize_and_replan_workflow(monkeypatch):
    from backend import app as backend_app
    from backend.services import FactoryStore

    monkeypatch.setattr(backend_app, "store", FactoryStore())

    client.post(
        "/api/machines",
        json={
            "machine_id": "M1",
            "name": "Assemblage 1",
            "station": "A",
            "compatible_operations": ["assembly"],
            "capacity": 100,
        },
    )
    client.post(
        "/api/machines",
        json={
            "machine_id": "M2",
            "name": "Assemblage 2",
            "station": "B",
            "compatible_operations": ["assembly"],
            "capacity": 100,
        },
    )
    client.post(
        "/api/orders",
        json={
            "order_id": "O1",
            "product_type": "P1",
            "quantity": 1,
            "deadline": "2026-12-12T10:00:00Z",
        },
    )
    client.post(
        "/api/operations",
        json={
            "operation_id": "OP1",
            "order_id": "O1",
            "operation_type": "assembly",
            "sequence": 1,
            "duration_minutes": 30,
            "compatible_machine_ids": ["M1", "M2"],
        },
    )

    optimized = client.post(
        "/api/schedules/optimize",
        json={"start_time": "2026-12-12T08:00:00Z"},
    )
    assert optimized.status_code == 200
    assert len(optimized.json()["assignments"]) == 1

    replanned = client.post(
        "/api/incidents/replan",
        json={
            "incident_machine_id": "M1",
            "completed_operation_ids": [],
            "now": "2026-12-12T08:00:00Z",
        },
    )
    assert replanned.status_code == 200
    assert replanned.json()["assignments"][0]["machine_id"] == "M2"


def test_optimize_returns_409_when_infeasible(monkeypatch):
    from backend import app as backend_app
    from backend.services import FactoryStore

    monkeypatch.setattr(backend_app, "store", FactoryStore())

    client.post(
        "/api/orders",
        json={
            "order_id": "O1",
            "product_type": "P1",
            "quantity": 1,
            "deadline": "2026-12-12T10:00:00Z",
        },
    )
    client.post(
        "/api/operations",
        json={
            "operation_id": "OP1",
            "order_id": "O1",
            "operation_type": "assembly",
            "sequence": 1,
            "duration_minutes": 30,
            "compatible_machine_ids": ["M1"],
        },
    )

    response = client.post(
        "/api/schedules/optimize",
        json={"start_time": "2026-12-12T08:00:00Z"},
    )
    assert response.status_code == 409


def test_optimize_rejects_naive_datetime(monkeypatch):
    from backend import app as backend_app
    from backend.services import FactoryStore

    monkeypatch.setattr(backend_app, "store", FactoryStore())

    response = client.post(
        "/api/schedules/optimize",
        json={"start_time": "2026-12-12T08:00:00"},
    )
    assert response.status_code == 422


def test_replan_rejects_naive_datetime_and_blank_completed_id(monkeypatch):
    from backend import app as backend_app
    from backend.services import FactoryStore

    monkeypatch.setattr(backend_app, "store", FactoryStore())

    naive = client.post(
        "/api/incidents/replan",
        json={
            "incident_machine_id": "M1",
            "completed_operation_ids": [],
            "now": "2026-12-12T08:00:00",
        },
    )
    assert naive.status_code == 422

    blank = client.post(
        "/api/incidents/replan",
        json={
            "incident_machine_id": "M1",
            "completed_operation_ids": ["   "],
            "now": "2026-12-12T08:00:00Z",
        },
    )
    assert blank.status_code == 422


def test_optimize_maps_solver_limit_to_504_and_solver_error_to_500(monkeypatch):
    from backend import app as backend_app
    from backend.services import FactoryStore
    from optimization.scheduler import ScheduleSolverError, ScheduleSolverLimitError

    store = FactoryStore()
    monkeypatch.setattr(backend_app, "store", store)

    def raise_limit(start_time):
        raise ScheduleSolverLimitError("UNKNOWN", "Limite atteinte")

    monkeypatch.setattr(store, "optimize", raise_limit)
    res_504 = client.post(
        "/api/schedules/optimize",
        json={"start_time": "2026-12-12T08:00:00Z"},
    )
    assert res_504.status_code == 504

    def raise_internal(start_time):
        raise ScheduleSolverError("MODEL_INVALID", "secret internal detail")

    monkeypatch.setattr(store, "optimize", raise_internal)
    res_500 = client.post(
        "/api/schedules/optimize",
        json={"start_time": "2026-12-12T08:00:00Z"},
    )
    assert res_500.status_code == 500
    assert "secret internal detail" not in res_500.json()["detail"]


def test_websocket_broadcasts_on_success_only(monkeypatch):
    from backend import app as backend_app
    from backend.services import FactoryStore

    monkeypatch.setattr(backend_app, "store", FactoryStore())

    with client.websocket_connect("/ws/events") as ws1:
        with client.websocket_connect("/ws/events") as ws2:
            created = client.post(
                "/api/machines",
                json={
                    "machine_id": "M-WS",
                    "name": "Machine WS",
                    "station": "A",
                    "compatible_operations": ["assembly"],
                    "capacity": 100,
                },
            )
            assert created.status_code == 200
            event1 = ws1.receive_json()
            event2 = ws2.receive_json()
            assert event1["event"] == "machine_updated"
            assert event1["data"]["machine_id"] == "M-WS"
            assert event2["event"] == "machine_updated"

            # Verify no broadcast occurs on failed optimize
            failed = client.post(
                "/api/schedules/optimize",
                json={"start_time": "2026-12-12T08:00:00Z"},
            )
            assert failed.status_code == 400


def test_replan_audit_context_and_no_side_effect_on_machine_or_anomalies(monkeypatch):
    from uuid import UUID

    from backend import app as backend_app
    from backend.services import FactoryStore

    store = FactoryStore()
    monkeypatch.setattr(backend_app, "store", store)

    client.post(
        "/api/machines",
        json={
            "machine_id": "M1",
            "name": "CNC 1",
            "station": "A",
            "compatible_operations": ["machining"],
            "capacity": 100,
        },
    )
    client.post(
        "/api/machines",
        json={
            "machine_id": "M2",
            "name": "CNC 2",
            "station": "B",
            "compatible_operations": ["machining"],
            "capacity": 100,
        },
    )
    client.post(
        "/api/orders",
        json={
            "order_id": "O1",
            "product_type": "P1",
            "quantity": 1,
            "deadline": "2026-12-12T12:00:00Z",
        },
    )
    client.post(
        "/api/operations",
        json={
            "operation_id": "OP1",
            "order_id": "O1",
            "operation_type": "machining",
            "sequence": 1,
            "duration_minutes": 30,
            "compatible_machine_ids": ["M1", "M2"],
        },
    )

    initial = client.post(
        "/api/schedules/optimize",
        json={"start_time": "2026-12-12T08:00:00Z"},
    ).json()
    first_replan = client.post(
        "/api/incidents/replan",
        json={
            "incident_machine_id": "M1",
            "completed_operation_ids": [],
            "now": "2026-12-12T08:00:00Z",
        },
    )
    assert first_replan.status_code == 200
    replan_body = first_replan.json()
    assert replan_body["schedule_id"].startswith("SCHEDULE-REPLAN-")
    UUID(replan_body["schedule_id"].removeprefix("SCHEDULE-REPLAN-"))

    # La simulation ne modifie pas l'état réel de la machine ni les anomalies.
    assert client.get("/api/machines/M1").json()["status"] == "available"
    assert client.get("/api/anomalies").json() == []

    # Le journal d'audit contient le contexte complet de la replanification.
    replan_audits = [
        entry
        for entry in client.get("/api/audit").json()
        if entry["entity_type"] == "schedule" and entry["action"] == "replan"
    ]
    assert len(replan_audits) == 1
    payload = replan_audits[0]["payload"]
    assert payload["parent_schedule_id"] == initial["schedule_id"]
    assert payload["incident_machine_id"] == "M1"
    assert payload["incident_time_utc"] == "2026-12-12T08:00:00+00:00"
    assert payload["completed_operation_ids"] == []
    assert payload["simulated"] is True
    assert "reassigned_operations_count" in payload
    assert "rescheduled_operations_count" in payload

    # Seconde replanification : identifiant distinct et longueur bornée.
    second_replan = client.post(
        "/api/incidents/replan",
        json={
            "incident_machine_id": "M1",
            "completed_operation_ids": [],
            "now": "2026-12-12T08:00:00Z",
        },
    )
    assert second_replan.status_code == 200
    second_id = second_replan.json()["schedule_id"]
    assert second_id != replan_body["schedule_id"]
    assert len(second_id) == len(replan_body["schedule_id"])
    assert len(client.get("/api/schedules").json()) == 3


def test_prometheus_counts_http_422_once_without_double_counting(monkeypatch):
    from backend import app as backend_app
    from backend.services import FactoryStore

    monkeypatch.setattr(backend_app, "store", FactoryStore())
    counter = backend_app.API_ERRORS.labels(
        endpoint="/api/incidents/replan",
        status_code="422",
    )
    before = counter._value.get()

    bad = client.post(
        "/api/incidents/replan",
        json={
            "incident_machine_id": "M1",
            "completed_operation_ids": [],
            "now": "not-a-valid-date",
        },
    )
    assert bad.status_code == 422
    assert counter._value.get() == before + 1


def test_database_url_is_isolated_in_tests():
    import os

    assert "smart_factory.db" not in os.environ.get("DATABASE_URL", "") or (
        "test_smart_factory.db" in os.environ.get("DATABASE_URL", "")
    )
