from fastapi.testclient import TestClient

from demo_service.app import create_app
from demo_service.config import Settings


def test_liveness_passes_but_readiness_never_does() -> None:
    """This is the whole point of the mode: the process is fine, traffic
    routing should still refuse to send it requests. See
    docs/adr/0002-readiness-liveness-semantics.md.
    """
    app = create_app(Settings(mode="broken-readiness"))

    with TestClient(app) as client:
        live = client.get("/health/live")
        assert live.status_code == 200

        for _ in range(5):
            ready = client.get("/health/ready")
            assert ready.status_code == 503
            assert ready.json()["status"] == "not-ready"
