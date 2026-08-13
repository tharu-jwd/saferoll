"""Test fixtures.

The history database is built by actually shelling out to
scripts/record_event.py rather than by CREATE TABLE statements copied into
the tests. The writer owns the schema; a hand-written copy here would keep
passing after the two drifted apart, which is the one bug these tests most
need to catch.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
RECORD_EVENT = REPO_ROOT / "scripts" / "record_event.py"


def record(db: Path, *args: str) -> str:
    result = subprocess.run(
        [sys.executable, str(RECORD_EVENT), "--db", str(db), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


@pytest.fixture
def empty_db(tmp_path: Path) -> Path:
    """A path where no history file exists - the fresh-clone case."""
    return tmp_path / "data" / "deployments.db"


@pytest.fixture
def history_db(tmp_path: Path) -> Path:
    """Two finished deployments: #1 healthy, then #2 that rolled back.

    Mirrors Scenario C: the second deploy became ready, failed its smoke
    test, and left #1's version running.
    """
    db = tmp_path / "deployments.db"

    first = record(
        db, "start", "--commit-sha", "a" * 40, "--version", "sha-aaa", "--mode", "healthy"
    )
    record(db, "event", first, "rollout_completed")
    record(db, "event", first, "smoke_checks_passed")
    record(db, "complete", first, "--status", "healthy")

    second = record(
        db, "start", "--commit-sha", "b" * 40, "--version", "sha-bbb", "--mode", "degraded"
    )
    record(db, "event", second, "rollout_completed")
    record(db, "event", second, "smoke_checks_failed", "--detail", "3/12 requests failed")
    record(
        db, "event", second, "rollback_initiated", "--detail", "post-deployment smoke test failed"
    )
    record(db, "event", second, "previous_version_restored")
    record(db, "complete", second, "--status", "rolled_back")

    return db
