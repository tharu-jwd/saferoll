from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from saferoll_dashboard.app import create_app
from saferoll_dashboard.config import Settings


def client_for(db_path: Path, demo_service_url: str = "") -> TestClient:
    settings = Settings(
        db_path=db_path,
        demo_service_url=demo_service_url,
        probe_timeout_seconds=0.5,
        recent_limit=20,
    )
    return TestClient(create_app(settings))


def test_index_lists_both_deployments(history_db: Path) -> None:
    response = client_for(history_db).get("/")
    assert response.status_code == 200
    assert "sha-aaa" in response.text
    assert "sha-bbb" in response.text


def test_index_shows_the_healthy_version_as_deployed(history_db: Path) -> None:
    body = client_for(history_db).get("/").text
    deployed_section = body.split("Recent deployments")[0]
    assert "sha-aaa" in deployed_section
    assert "sha-bbb" not in deployed_section


def test_index_explains_itself_when_there_is_no_history(empty_db: Path) -> None:
    response = client_for(empty_db).get("/")
    assert response.status_code == 200
    assert "No deployment history yet" in response.text
    assert "make demo-a" in response.text


def test_detail_renders_the_timeline_in_order(history_db: Path) -> None:
    body = client_for(history_db).get("/deployments/2").text
    expected = [
        "Deployment started",
        "Kubernetes rollout completed",
        "Smoke checks failed",
        "Rollback initiated",
        "Previous version restored",
    ]
    positions = [body.index(label) for label in expected]
    assert positions == sorted(positions)


def test_detail_shows_the_rollback_reason(history_db: Path) -> None:
    body = client_for(history_db).get("/deployments/2").text
    assert "post-deployment smoke test failed" in body


def test_detail_shows_the_full_commit_sha(history_db: Path) -> None:
    assert "b" * 40 in client_for(history_db).get("/deployments/2").text


def test_unknown_deployment_is_404(history_db: Path) -> None:
    assert client_for(history_db).get("/deployments/999").status_code == 404


def test_detail_without_history_is_404(empty_db: Path) -> None:
    assert client_for(empty_db).get("/deployments/1").status_code == 404


def test_health_card_says_when_probing_is_disabled(history_db: Path) -> None:
    assert "not probed" in client_for(history_db).get("/").text


def test_unreachable_service_does_not_break_the_page(history_db: Path) -> None:
    """A dashboard that 500s when the thing it monitors is down is useless."""
    response = client_for(history_db, demo_service_url="http://127.0.0.1:1").get("/")
    assert response.status_code == 200
    assert "unreachable" in response.text


@pytest.mark.parametrize("method", ["post", "put", "delete", "patch"])
def test_there_are_no_write_routes(history_db: Path, method: str) -> None:
    """Read-only is a property of the app, not just of the templates."""
    response = getattr(client_for(history_db), method)("/deployments/1")
    assert response.status_code == 405
