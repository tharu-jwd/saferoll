from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from conftest import record

from saferoll_dashboard.store import DeploymentStore, HistoryUnavailable


def test_recent_returns_newest_first(history_db: Path) -> None:
    store = DeploymentStore(history_db)
    deployments = store.recent(20)
    assert [d.id for d in deployments] == [2, 1]


def test_recent_respects_limit(history_db: Path) -> None:
    assert len(DeploymentStore(history_db).recent(1)) == 1


def test_current_ignores_a_rolled_back_deployment(history_db: Path) -> None:
    """The point of the whole project, expressed as one assertion.

    #2 is the newest deployment but it rolled back, so #1's version is what
    the cluster is actually running. A dashboard that reported #2 as the
    deployed version would be wrong in precisely the situation it exists to
    explain.
    """
    current = DeploymentStore(history_db).current()
    assert current is not None
    assert current.id == 1
    assert current.version == "sha-aaa"


def test_current_reports_a_deploy_still_in_flight(history_db: Path) -> None:
    record(
        history_db, "start", "--commit-sha", "c" * 40, "--version", "sha-ccc", "--mode", "healthy"
    )
    current = DeploymentStore(history_db).current()
    assert current is not None
    assert current.id == 3
    assert current.status == "deploying"


def test_current_is_none_when_nothing_succeeded(tmp_path: Path) -> None:
    db = tmp_path / "only-failures.db"
    deployment_id = record(
        db, "start", "--commit-sha", "d" * 40, "--version", "sha-ddd", "--mode", "broken-readiness"
    )
    record(db, "complete", deployment_id, "--status", "failed")
    assert DeploymentStore(db).current() is None


def test_events_are_oldest_first(history_db: Path) -> None:
    names = [event.name for event in DeploymentStore(history_db).events(2)]
    assert names == [
        "deployment_started",
        "rollout_completed",
        "smoke_checks_failed",
        "rollback_initiated",
        "previous_version_restored",
        "status:rolled_back",
    ]


def test_event_detail_is_preserved(history_db: Path) -> None:
    events = {e.name: e.detail for e in DeploymentStore(history_db).events(2)}
    assert events["rollback_initiated"] == "post-deployment smoke test failed"
    assert events["previous_version_restored"] is None


def test_get_unknown_deployment_is_none(history_db: Path) -> None:
    assert DeploymentStore(history_db).get(999) is None


def test_short_sha_is_twelve_characters(history_db: Path) -> None:
    deployment = DeploymentStore(history_db).get(1)
    assert deployment is not None
    assert deployment.short_sha == "a" * 12


def test_missing_history_raises(empty_db: Path) -> None:
    with pytest.raises(HistoryUnavailable):
        DeploymentStore(empty_db).recent(20)


def test_connection_really_is_read_only(history_db: Path) -> None:
    """mode=ro is load-bearing, so assert the driver enforces it."""
    store = DeploymentStore(history_db)
    conn = store._connect()
    try:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("DELETE FROM deployments")
    finally:
        conn.close()


def test_path_containing_a_space_still_opens(tmp_path: Path) -> None:
    """The URI is built with as_uri(), so odd paths percent-encode safely."""
    db = tmp_path / "some dir" / "deploy history.db"
    record(db, "start", "--commit-sha", "e" * 40, "--version", "sha-eee", "--mode", "healthy")
    assert len(DeploymentStore(db).recent(20)) == 1
