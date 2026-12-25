"""Scénario de bout en bout local (données fictives) du périmètre Zakaria."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from agents.planning import PlanningAgent
from agents.resources import ResourceAgent
from backend import app as backend_app
from backend.services import SQLAlchemyFactoryStore
from shared.enums import AgentType, MachineStatus
from shared.schemas import (
    Machine,
    NegotiationRequest,
    ProductionOperation,
    ProductionOrder,
)

START = datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)


def test_zakaria_full_local_e2e_workflow(tmp_path, monkeypatch):
    db_url = f"sqlite:///{(tmp_path / 'e2e_factory.db').as_posix()}"
    store = SQLAlchemyFactoryStore(db_url)
    monkeypatch.setattr(backend_app, "store", store)
    client = TestClient(backend_app.app)

    try:
        with client.websocket_connect("/ws/events") as ws:
            # 1. Enregistrement des machines et ordres
            m1 = client.post(
                "/api/machines",
                json={
                    "machine_id": "M1",
                    "name": "Presse 1",
                    "station": "A",
                    "compatible_operations": ["assembly"],
                    "capacity": 100,
                },
            )
            m2 = client.post(
                "/api/machines",
                json={
                    "machine_id": "M2",
                    "name": "Presse 2",
                    "station": "B",
                    "compatible_operations": ["assembly"],
                    "capacity": 100,
                },
            )
            assert m1.status_code == 200 and m2.status_code == 200
            assert ws.receive_json()["event"] == "machine_updated"
            assert ws.receive_json()["event"] == "machine_updated"

            order = client.post(
                "/api/orders",
                json={
                    "order_id": "ORD-E2E",
                    "product_type": "Valve",
                    "quantity": 10,
                    "deadline": (START + timedelta(hours=2)).isoformat(),
                },
            )
            assert order.status_code == 200
            assert ws.receive_json()["event"] == "order_created"

            op1 = client.post(
                "/api/operations",
                json={
                    "operation_id": "OP1",
                    "order_id": "ORD-E2E",
                    "operation_type": "assembly",
                    "sequence": 1,
                    "duration_minutes": 20,
                    "compatible_machine_ids": ["M1"],
                },
            )
            op2 = client.post(
                "/api/operations",
                json={
                    "operation_id": "OP2",
                    "order_id": "ORD-E2E",
                    "operation_type": "assembly",
                    "sequence": 2,
                    "duration_minutes": 30,
                    "compatible_machine_ids": ["M1", "M2"],
                },
            )
            assert op1.status_code == 200 and op2.status_code == 200
            assert ws.receive_json()["event"] == "operation_created"
            assert ws.receive_json()["event"] == "operation_created"

            # 2. Génération du planning CP-SAT initial
            opt_res = client.post(
                "/api/schedules/optimize",
                json={"start_time": START.isoformat()},
            )
            assert opt_res.status_code == 200
            initial_schedule = opt_res.json()
            assert len(initial_schedule["assignments"]) == 2
            ws_opt = ws.receive_json()
            assert ws_opt["event"] == "schedule_updated"

            # 3. Validation croisée réelle PlanningAgent -> ResourceAgent
            machines = [
                Machine.model_validate(x) for x in client.get("/api/machines").json()
            ]
            orders = [
                ProductionOrder.model_validate(x)
                for x in client.get("/api/orders").json()
            ]
            operations = [
                ProductionOperation.model_validate(x)
                for x in client.get("/api/operations").json()
            ]
            current = store.require_current_schedule()
            proposal = PlanningAgent().propose(
                NegotiationRequest(
                    alert_id="ALERT-E2E",
                    machine_id="M1",
                    recipient=AgentType.PLANNING,
                    objective="Replanifier après anomalie",
                    timestamp=START,
                ),
                orders,
                operations,
                machines,
                current,
            )
            assert proposal.feasible is True
            assert ResourceAgent().validate_proposal(
                proposal, machines, operations, current
            )

            # 4. Incident simulé après achèvement de OP1 (t + 20 min)
            replan_time = START + timedelta(minutes=20)
            replan_res = client.post(
                "/api/incidents/replan",
                json={
                    "incident_machine_id": "M1",
                    "completed_operation_ids": ["OP1"],
                    "now": replan_time.isoformat(),
                },
            )
            assert replan_res.status_code == 200
            replanned = replan_res.json()
            ws_replan = ws.receive_json()
            assert ws_replan["event"] == "replanning_triggered"

            by_op = {a["operation_id"]: a for a in replanned["assignments"]}
            assert by_op["OP1"]["machine_id"] == "M1"  # opération terminée conservée
            assert by_op["OP2"]["machine_id"] == "M2"  # réaffectée après incident M1

            # 5. Vérification métriques Prometheus
            metrics_text = client.get("/metrics").text
            assert "smart_factory_optimizations_total" in metrics_text
            assert "smart_factory_replannings_total" in metrics_text
            assert "smart_factory_ws_active_connections" in metrics_text
            assert "smart_factory_http_request_duration_seconds" in metrics_text
    finally:
        store.close()

    # 6. Persistance après redémarrage
    reloaded = SQLAlchemyFactoryStore(db_url)
    try:
        assert len(reloaded.list_schedules()) == 2
        assert (
            reloaded.require_current_schedule().schedule_id == replanned["schedule_id"]
        )
        assert all(
            m.status == MachineStatus.AVAILABLE for m in reloaded.list_machines()
        )
    finally:
        reloaded.close()
