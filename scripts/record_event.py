#!/usr/bin/env python3
"""Append deployment lifecycle events to the dashboard's SQLite store.

scripts/deploy.sh calls this at each stage of a deploy - start, rollout
complete, smoke result, rollback - so the dashboard can render the
timeline described in Saferoll.md rather than just the cluster's current
state. Kept as a small stdlib-only CLI, same reasoning as smoke_test.py.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

DEFAULT_DB_PATH = os.environ.get("DASHBOARD_DB_PATH", "dashboard/data/deployments.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS deployments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    commit_sha TEXT NOT NULL,
    version TEXT NOT NULL,
    mode TEXT NOT NULL,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    status TEXT NOT NULL DEFAULT 'deploying'
);

CREATE TABLE IF NOT EXISTS deployment_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    deployment_id INTEGER NOT NULL REFERENCES deployments(id),
    name TEXT NOT NULL,
    detail TEXT,
    at TEXT NOT NULL
);
"""


def _connect(db_path: str) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA)
    return conn


def _now() -> str:
    return datetime.now(UTC).isoformat()


def cmd_start(args: argparse.Namespace) -> int:
    conn = _connect(args.db)
    with conn:
        cursor = conn.execute(
            "INSERT INTO deployments (commit_sha, version, mode, started_at, status) "
            "VALUES (?, ?, ?, ?, 'deploying')",
            (args.commit_sha, args.version, args.mode, _now()),
        )
        deployment_id = cursor.lastrowid
        # CI passes --build-url so the dashboard timeline can start at "build
        # passed", as Saferoll.md describes it. Inserted before
        # deployment_started because the build genuinely did happen first and
        # the dashboard renders events in insertion order. A local deploy has
        # no build stage in front of it and passes an empty string, so its
        # timeline honestly starts at deployment_started rather than claiming
        # a build that never ran.
        if args.build_url:
            conn.execute(
                "INSERT INTO deployment_events (deployment_id, name, detail, at) "
                "VALUES (?, ?, ?, ?)",
                (deployment_id, "build_passed", args.build_url, _now()),
            )
        conn.execute(
            "INSERT INTO deployment_events (deployment_id, name, detail, at) VALUES (?, ?, ?, ?)",
            (deployment_id, "deployment_started", None, _now()),
        )
    print(deployment_id)
    return 0


def cmd_event(args: argparse.Namespace) -> int:
    conn = _connect(args.db)
    with conn:
        conn.execute(
            "INSERT INTO deployment_events (deployment_id, name, detail, at) VALUES (?, ?, ?, ?)",
            (args.deployment_id, args.name, args.detail, _now()),
        )
    return 0


def cmd_complete(args: argparse.Namespace) -> int:
    conn = _connect(args.db)
    with conn:
        conn.execute(
            "UPDATE deployments SET status = ?, completed_at = ? WHERE id = ?",
            (args.status, _now(), args.deployment_id),
        )
        conn.execute(
            "INSERT INTO deployment_events (deployment_id, name, detail, at) VALUES (?, ?, ?, ?)",
            (args.deployment_id, f"status:{args.status}", None, _now()),
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=DEFAULT_DB_PATH, help="path to the SQLite file")
    sub = parser.add_subparsers(dest="command", required=True)

    p_start = sub.add_parser("start", help="record a new deployment attempt; prints its id")
    p_start.add_argument("--commit-sha", required=True)
    p_start.add_argument("--version", required=True)
    p_start.add_argument(
        "--mode", required=True, choices=["healthy", "broken-readiness", "degraded"]
    )
    p_start.add_argument(
        "--build-url",
        default="",
        help="link to the build that produced this image; empty means no build stage ran",
    )
    p_start.set_defaults(func=cmd_start)

    p_event = sub.add_parser("event", help="record a timeline event for a deployment")
    p_event.add_argument("deployment_id", type=int)
    p_event.add_argument("name")
    p_event.add_argument("--detail", default=None)
    p_event.set_defaults(func=cmd_event)

    p_complete = sub.add_parser("complete", help="mark a deployment finished")
    p_complete.add_argument("deployment_id", type=int)
    p_complete.add_argument("--status", required=True, choices=["healthy", "failed", "rolled_back"])
    p_complete.set_defaults(func=cmd_complete)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    result: int = args.func(args)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
