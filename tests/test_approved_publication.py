"""Publication isolée d'une décision approuvée, avec données fictives."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

from agents.coordinator.industrial_context import (
    IndustrialSnapshot,
    InMemoryContextProvider,
)
from agents.coordinator.reactive_agent import ReactiveCoordinatorAgent
from agents.mocks.supervision import MockSupervisionAgent
from agents.planning import PlanningAgent
from agents.resources import ResourceAgent
from agents.supervision.cooler import CoolerSupervisionAgent
from backend import app as backend_app
from backend.approved import ApprovedWorkflowBridge
from backend.services import SQLAlchemyFactoryStore
from models.cooler_dataset import SENSORS
from models.cooler_inference import CoolerPredictor
from negotiation.arbitration import NegotiationPolicy
from orchestration.approval import ApprovalPolicy, ApprovalRequest
from orchestration.graph import create_industrial_graph
from orchestration.persistence import new_thread_id
from orchestration.runtime import AgentEndpoints, LocalAgents, open_runtime
from shared.enums import ActionType, AgentType, DecisionStatus, Severity
from shared.schemas import (
    AnomalyAlert,
    Decision,
    Machine,
    ProductionOperation,
    ProductionOrder,
    ProductionSchedule,
    Proposal,
    ProposedAction,
    ScheduleAssignment,
    SensorReading,
)


def build_case(tmp_path, monkeypatch, database_url=None):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    start = now + timedelta(minutes=10)
    machines = [
        Machine(
            machine_id=machine_id,
            name=machine_id,
            station="assembly",
            severity=Severity.NORMAL,
            compatible_operations=["assembly"],
            capacity=100,
        )
        for machine_id in ("M1", "M2")
    ]
    order = ProductionOrder(
        order_id="O1",
        product_type="fictif",
        quantity=1,
        deadline=start + timedelta(hours=2),
    )
    operation = ProductionOperation(
        operation_id="OP1",
        order_id="O1",
        operation_type="assembly",
        sequence=1,
        duration_minutes=20,
        compatible_machine_ids=["M1", "M2"],
    )
    current = ProductionSchedule(
        schedule_id="base",
        assignments=[
            ScheduleAssignment(
                operation_id="OP1",
                order_id="O1",
                machine_id="M1",
                start_time=start,
                end_time=start + timedelta(minutes=20),
            )
        ],
    )
    candidate = current.model_copy(
        update={
            "schedule_id": "approved",
            "assignments": [
                current.assignments[0].model_copy(update={"machine_id": "M2"})
            ],
        }
    )
    reading = SensorReading(machine_id="M1", timestamp=now)
    alert = AnomalyAlert(
        machine_id="M1",
        severity=Severity.CRITICAL,
        confidence=0.9,
        description="fictif",
        sensor_reading=reading,
        model_version="test",
    )
    proposal = Proposal(
        request_id="request",
        negotiation_id="negotiation",
        agent=AgentType.RESOURCES,
        actions=[
            ProposedAction(
                action_type=ActionType.REALLOCATE,
                machine_id="M1",
                target_machine_id="M2",
                operation_ids=["OP1"],
            )
        ],
        proposed_schedule=candidate,
        explanation="test",
        feasible=True,
        estimated_delay_minutes=0,
    )
    decision = Decision(
        alert_id=alert.alert_id,
        selected_proposal_id=proposal.proposal_id,
        actions=proposal.actions,
        explanation="approved",
        status=DecisionStatus.APPROVED,
        approved_by="operator",
    )
    provider = InMemoryContextProvider(
        IndustrialSnapshot(
            machines=machines,
            sensor_readings=[reading],
            orders=[order],
            operations=[operation],
            current_schedule=current,
        )
    )
    policy = ApprovalPolicy(b"x" * 32, {"operator"}, provider=provider)
    request = policy.request(decision)
    proof = policy.attest(request, authenticated_actor="operator", approve=True)
    state = {
        "decision": decision,
        "alert": alert,
        "valid_proposals": [proposal],
        "current_schedule": current,
        "machines": machines,
        "orders": [order],
        "operations": [operation],
        "approval_audit": [
            {
                "outcome": "approved",
                "decision_id": decision.decision_id,
                "request_id": request.request_id,
                "approver": "operator",
                "expires_at": request.expires_at.isoformat(),
                "context_revision": provider.snapshot().stamp.revision,
            }
        ],
    }

    class Runner:
        async def snapshot(self, thread_id):
            assert thread_id == "thread"
            return SimpleNamespace(next=(), values=state)

    store = SQLAlchemyFactoryStore(
        database_url or f"sqlite:///{(tmp_path / 'approved.db').as_posix()}"
    )
    for machine in machines:
        store.add_machine(machine)
    store.add_order(order)
    store.add_operation(operation)
    store.set_current_schedule(current)
    monkeypatch.setattr(backend_app, "store", store)
    monkeypatch.setattr(
        backend_app.app.state,
        "approved_workflow_bridge",
        ApprovedWorkflowBridge(Runner(), policy),
        raising=False,
    )
    payload = {
        "thread_id": "thread",
        "approval_request": request.model_dump(mode="json"),
        "approval_proof": proof,
        "expected_schedule_id": "base",
        "expected_version": 1,
    }
    return store, state, payload


def test_publish_approved_once_and_notify(tmp_path, monkeypatch):
    store, state, payload = build_case(tmp_path, monkeypatch)
    try:
        with TestClient(backend_app.app) as client:
            with client.websocket_connect("/ws/events") as socket:
                first = client.post("/api/schedules/approved", json=payload)
                assert first.status_code == 200
                assert socket.receive_json()["event"] == "schedule_updated"
                second = client.post("/api/schedules/approved", json=payload)
                assert second.status_code == 200
                assert len(store.list_schedules()) == 2
                assert client.get("/api/schedules/current/version").json() == {
                    "schedule_id": "approved",
                    "version": 2,
                }
                audit = [
                    a
                    for a in store.list_audit_entries()
                    if a["action"] == "approved_proposal"
                ]
                assert len(audit) == 1
                assert (
                    audit[0]["payload"]["decision_id"] == state["decision"].decision_id
                )
    finally:
        store.close()


def test_reject_invalid_approval_and_stale_version(tmp_path, monkeypatch):
    store, state, payload = build_case(tmp_path, monkeypatch)
    try:
        client = TestClient(backend_app.app)
        bad = {
            **payload,
            "approval_proof": {**payload["approval_proof"], "approved": False},
        }
        assert client.post("/api/schedules/approved", json=bad).status_code == 403
        assert (
            client.post(
                "/api/schedules/approved", json={**payload, "expected_version": 0}
            ).status_code
            == 409
        )
        state["valid_proposals"][0].proposed_schedule.assignments[
            0
        ].end_time += timedelta(minutes=1)
        assert client.post("/api/schedules/approved", json=payload).status_code == 403
        assert len(store.list_schedules()) == 1
    finally:
        store.close()


def test_reject_missing_approval(tmp_path, monkeypatch):
    store, state, payload = build_case(tmp_path, monkeypatch)
    try:
        state["approval_audit"] = []
        response = TestClient(backend_app.app).post(
            "/api/schedules/approved", json=payload
        )
        assert response.status_code == 403
        assert len(store.list_schedules()) == 1
    finally:
        store.close()


def test_reject_duplicate_assignment(tmp_path, monkeypatch):
    store, state, payload = build_case(tmp_path, monkeypatch)
    try:
        schedule = state["valid_proposals"][0].proposed_schedule
        schedule.assignments.append(schedule.assignments[0].model_copy())
        response = TestClient(backend_app.app).post(
            "/api/schedules/approved", json=payload
        )
        assert response.status_code == 403
        assert len(store.list_schedules()) == 1
    finally:
        store.close()


def test_transaction_rolls_back_if_audit_fails(tmp_path, monkeypatch):
    store, state, _ = build_case(tmp_path, monkeypatch)
    proposal = state["valid_proposals"][0]
    decision = state["decision"]

    def reject_audit(*args, **kwargs):
        raise RuntimeError("simulated audit failure")

    monkeypatch.setattr(store, "_audit", reject_audit)
    try:
        with pytest.raises(RuntimeError, match="simulated audit failure"):
            store.apply_approved_schedule(
                proposal.proposed_schedule,
                decision,
                alert_id=decision.alert_id,
                proposal_id=proposal.proposal_id,
                parent_schedule_id="base",
                expected_version=1,
            )
        assert len(store.list_schedules()) == 1
        assert store.list_decisions() == []
    finally:
        store.close()


def test_concurrent_publication_creates_one_version(tmp_path, monkeypatch):
    store, state, _ = build_case(tmp_path, monkeypatch)
    proposal = state["valid_proposals"][0]
    decision = state["decision"]

    def publish():
        return store.apply_approved_schedule(
            proposal.proposed_schedule,
            decision,
            alert_id=decision.alert_id,
            proposal_id=proposal.proposal_id,
            parent_schedule_id="base",
            expected_version=1,
        )

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: publish(), range(2)))
        assert sorted(results) == [False, True]
        assert len(store.list_schedules()) == 2
    finally:
        store.close()


def test_unconfigured_bridge_refuses_publication(tmp_path, monkeypatch):
    store, _, payload = build_case(tmp_path, monkeypatch)
    monkeypatch.delattr(
        backend_app.app.state, "approved_workflow_bridge", raising=False
    )
    try:
        response = TestClient(backend_app.app).post(
            "/api/schedules/approved", json=payload
        )
        assert response.status_code == 503
        assert len(store.list_schedules()) == 1
    finally:
        store.close()


@pytest.mark.skipif(
    not os.getenv("SMART_FACTORY_TEST_POSTGRES_URL"),
    reason="Requires an isolated PostgreSQL validation database.",
)
def test_approved_publication_on_isolated_postgres(tmp_path, monkeypatch):
    store, state, payload = build_case(
        tmp_path, monkeypatch, os.environ["SMART_FACTORY_TEST_POSTGRES_URL"]
    )
    try:
        with TestClient(backend_app.app) as client:
            with client.websocket_connect("/ws/events") as socket:
                stale = {**payload, "expected_version": 0}
                assert (
                    client.post("/api/schedules/approved", json=stale).status_code
                    == 409
                )
                invalid = {
                    **payload,
                    "approval_proof": {**payload["approval_proof"], "approved": False},
                }
                assert (
                    client.post("/api/schedules/approved", json=invalid).status_code
                    == 403
                )
                assert (
                    client.post("/api/schedules/approved", json=payload).status_code
                    == 200
                )
                assert socket.receive_json()["event"] == "schedule_updated"
                assert (
                    client.post("/api/schedules/approved", json=payload).status_code
                    == 200
                )
                assert (
                    client.get("/api/schedules/current/version").json()["version"] == 2
                )
                assert (
                    client.post("/api/schedules/approved", json=stale).status_code
                    == 200
                )
                assert len(store.list_schedules()) == 2
                assert state["decision"].decision_id in {
                    item.decision_id for item in store.list_decisions()
                }
    finally:
        store.close()

    reopened = SQLAlchemyFactoryStore(os.environ["SMART_FACTORY_TEST_POSTGRES_URL"])
    try:
        assert reopened.require_current_schedule().schedule_id == "approved"
        assert reopened.get_current_schedule_version()["version"] == 2
    finally:
        reopened.close()


@pytest.mark.anyio
async def test_local_graph_uses_real_zakaria_agents(tmp_path, monkeypatch):
    store, state, _ = build_case(tmp_path, monkeypatch)
    try:
        graph = create_industrial_graph(
            MockSupervisionAgent(Severity.CRITICAL),
            ReactiveCoordinatorAgent(),
            PlanningAgent(),
            ResourceAgent(),
            negotiation_policy=NegotiationPolicy(max_rounds=1),
        )
        result = await graph.ainvoke(
            {
                "sensor_reading": state["alert"].sensor_reading,
                "machines": state["machines"],
                "orders": state["orders"],
                "operations": state["operations"],
                "current_schedule": state["current_schedule"],
            }
        )
        assert {proposal.agent for proposal in result["proposals"]} == {
            AgentType.PLANNING,
            AgentType.RESOURCES,
        }
        assert result["negotiation_outcome"] == "selected"
        selected = result["decision"].selected_proposal_id
        assert any(
            proposal.proposal_id == selected and proposal.agent == AgentType.RESOURCES
            for proposal in result["valid_proposals"]
        )
    finally:
        store.close()


@pytest.mark.anyio
async def test_real_workflow_checkpoint_publishes_approved_schedule(
    tmp_path, monkeypatch
):
    store, state, _ = build_case(tmp_path, monkeypatch)
    policy = backend_app.app.state.approved_workflow_bridge.policy
    provider = policy.provider
    try:
        async with open_runtime(
            provider,
            "M1",
            endpoints=AgentEndpoints(),
            local=LocalAgents(
                MockSupervisionAgent(Severity.CRITICAL),
                PlanningAgent(),
                ResourceAgent(),
            ),
            approval_policy=policy,
        ) as runtime:
            thread_id = new_thread_id()
            pending = await runtime.runner.start(thread_id, runtime.state)
            assert pending["decision"].selected_proposal_id is not None
            request = ApprovalRequest.model_validate(pending["approval_request"])
            proof = policy.attest(request, authenticated_actor="operator", approve=True)
            final = await runtime.runner.resume(thread_id, proof)
            assert final["decision"].status == DecisionStatus.APPROVED
            backend_app.app.state.approved_workflow_bridge = ApprovedWorkflowBridge(
                runtime.runner, policy
            )
            payload = {
                "thread_id": thread_id,
                "approval_request": request.model_dump(mode="json"),
                "approval_proof": proof,
                "expected_schedule_id": "base",
                "expected_version": 1,
            }
            async with AsyncClient(
                transport=ASGITransport(app=backend_app.app),
                base_url="http://testserver",
            ) as client:
                response = await client.post("/api/schedules/approved", json=payload)
                assert response.status_code == 200, response.text
                assert (
                    response.json()["schedule_id"]
                    == store.require_current_schedule().schedule_id
                )
    finally:
        store.close()


def test_real_cooler_model_accepts_explicitly_synthetic_cycle():
    import numpy as np

    reading = SensorReading(machine_id="SYNTHETIC-M1")
    cycle = np.zeros(sum(SENSORS.values()), dtype=np.float32)
    agent = CoolerSupervisionAgent(CoolerPredictor(), lambda _: cycle)
    alert = agent.analyze(reading)
    assert alert.machine_id == reading.machine_id
    assert alert.sensor_reading == reading
    assert alert.model_version.startswith("cooler_raw_xgboost-")
    assert alert.severity in {Severity.NORMAL, Severity.WARNING, Severity.CRITICAL}


@pytest.fixture
def anyio_backend():
    return "asyncio"
