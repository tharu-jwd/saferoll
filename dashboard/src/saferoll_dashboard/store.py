"""Read-only queries over the deployment history SQLite file.

scripts/record_event.py owns this schema and is its only writer. The
dashboard opens connections with SQLite's `mode=ro` URI flag so read-only
is enforced by the driver rather than by convention: a mistake in a route
or a template cannot corrupt the deployment record it is meant to be
reporting on.

The history file is gitignored local state, so "the file isn't there yet"
is the normal condition on a fresh clone, not an error worth a stack
trace. It surfaces as HistoryUnavailable and the UI explains how to create
one.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

VALID_STATUSES = ("deploying", "healthy", "failed", "rolled_back")


class HistoryUnavailable(RuntimeError):
    """The history file is missing, or present but not readable."""


@dataclass(frozen=True)
class Deployment:
    id: int
    commit_sha: str
    version: str
    mode: str
    started_at: str
    completed_at: str | None
    status: str

    @property
    def short_sha(self) -> str:
        # Long enough to be unambiguous in a repo this size, short enough to
        # keep the table scannable. Matches the tag CI builds ("sha-" + 12).
        return self.commit_sha[:12]

    @property
    def is_finished(self) -> bool:
        return self.status != "deploying"


@dataclass(frozen=True)
class Event:
    name: str
    detail: str | None
    at: str


def _to_deployment(row: sqlite3.Row) -> Deployment:
    completed_at = row["completed_at"]
    return Deployment(
        id=int(row["id"]),
        commit_sha=str(row["commit_sha"]),
        version=str(row["version"]),
        mode=str(row["mode"]),
        started_at=str(row["started_at"]),
        completed_at=None if completed_at is None else str(completed_at),
        status=str(row["status"]),
    )


def _to_event(row: sqlite3.Row) -> Event:
    detail = row["detail"]
    return Event(
        name=str(row["name"]),
        detail=None if detail is None else str(detail),
        at=str(row["at"]),
    )


class DeploymentStore:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    @property
    def db_path(self) -> Path:
        return self._db_path

    def _connect(self) -> sqlite3.Connection:
        if not self._db_path.exists():
            raise HistoryUnavailable(f"no deployment history at {self._db_path}")
        # as_uri() percent-encodes, so a path containing a space or a '?'
        # can't corrupt the query string we append to it.
        uri = f"{self._db_path.resolve().as_uri()}?mode=ro"
        try:
            conn = sqlite3.connect(uri, uri=True, timeout=5.0)
        except sqlite3.Error as exc:
            raise HistoryUnavailable(f"cannot open {self._db_path}: {exc}") from exc
        conn.row_factory = sqlite3.Row
        return conn

    def recent(self, limit: int) -> list[Deployment]:
        """Most recent deployments first.

        Ordered by id rather than started_at: ids are the writer's own
        sequence, so two deploys started inside the same clock resolution
        still come back in the order they actually happened.
        """
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM deployments ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [_to_deployment(row) for row in rows]

    def get(self, deployment_id: int) -> Deployment | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM deployments WHERE id = ?", (deployment_id,)
            ).fetchone()
        return None if row is None else _to_deployment(row)

    def events(self, deployment_id: int) -> list[Event]:
        """A deployment's events, oldest first - the order they'll render in."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM deployment_events WHERE deployment_id = ? ORDER BY id ASC",
                (deployment_id,),
            ).fetchall()
        return [_to_event(row) for row in rows]

    def current(self) -> Deployment | None:
        """The deployment whose version the cluster should currently be running.

        Not simply "the newest row". A deploy that rolled back left the
        *previous* version running, so it isn't what's deployed - and a
        failed one left the cluster in a state nobody should describe as
        deployed either. The newest row that ended healthy is the honest
        answer, with one exception: a deploy still in flight is reported as
        such, because "current version" is genuinely unsettled while a
        rollout is mid-flight.
        """
        with closing(self._connect()) as conn:
            in_flight = conn.execute(
                "SELECT * FROM deployments WHERE status = 'deploying' ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if in_flight is not None:
                return _to_deployment(in_flight)
            row = conn.execute(
                "SELECT * FROM deployments WHERE status = 'healthy' ORDER BY id DESC LIMIT 1"
            ).fetchone()
        return None if row is None else _to_deployment(row)
