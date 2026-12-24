from fastapi.testclient import TestClient

from backend.app import app

client = TestClient(app)


def test_health_reports_local_mode():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "mode": "local"}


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
