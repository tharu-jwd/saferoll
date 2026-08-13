from fastapi.testclient import TestClient

from demo_service.app import create_app
from demo_service.config import Settings


def test_full_endpoint_set_in_healthy_mode() -> None:
    app = create_app(Settings(mode="healthy", app_version="test-sha"))

    with TestClient(app) as client:
        root = client.get("/")
        assert root.status_code == 200
        assert root.json() == {"service": "demo-service", "version": "test-sha", "mode": "healthy"}

        live = client.get("/health/live")
        assert live.status_code == 200

        ready = client.get("/health/ready")
        assert ready.status_code == 200
        assert ready.json()["status"] == "ready"

        version = client.get("/api/version")
        assert version.status_code == 200
        assert version.json() == {"version": "test-sha", "mode": "healthy"}

        roll = client.get("/api/roll")
        assert roll.status_code == 200
        assert 1 <= roll.json()["roll"] <= 6


def test_metrics_endpoint_exposes_expected_series() -> None:
    app = create_app(Settings(mode="healthy"))

    with TestClient(app) as client:
        client.get("/")  # generate at least one sample
        metrics = client.get("/metrics")

    assert metrics.status_code == 200
    body = metrics.text
    assert "http_requests_total" in body
    assert "http_request_duration_seconds" in body
    assert "app_info" in body
