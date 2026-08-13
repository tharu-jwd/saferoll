from fastapi.testclient import TestClient

from demo_service.app import create_app
from demo_service.config import Settings


def test_readiness_still_passes_while_degraded() -> None:
    """Degraded mode is designed to slip past health checks - see
    docs/adr/0002-readiness-liveness-semantics.md. If this test ever
    fails, the demo scenario it backs (metrics catch what probes miss)
    no longer holds.
    """
    app = create_app(Settings(mode="degraded", degraded_fail_every_n=2, degraded_latency_ms=0))

    with TestClient(app) as client:
        assert client.get("/health/live").status_code == 200
        assert client.get("/health/ready").status_code == 200


def test_business_endpoint_fails_deterministically() -> None:
    app = create_app(Settings(mode="degraded", degraded_fail_every_n=2, degraded_latency_ms=0))

    with TestClient(app) as client:
        statuses = [client.get("/api/roll").status_code for _ in range(6)]

    assert statuses == [200, 500, 200, 500, 200, 500]
