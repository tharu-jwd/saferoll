"""Dashboard configuration, sourced entirely from the environment.

A plain dataclass over os.environ rather than pydantic-settings, which
demo-service uses. The dashboard has three knobs and no validation
requirements beyond "is this an int", so the second dependency would buy
nothing. DASHBOARD_DB_PATH is deliberately the same variable name
scripts/record_event.py reads, so pointing the writer and the reader at a
different history file is one export rather than two.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_DB_PATH = "dashboard/data/deployments.db"


@dataclass(frozen=True)
class Settings:
    db_path: Path

    # Where the dashboard probes for live health. Empty disables probing and
    # the UI says so, rather than showing a red "unreachable" that only means
    # nobody set up a port-forward. See scripts/kind-cluster.sh.
    demo_service_url: str

    probe_timeout_seconds: float
    recent_limit: int


def load_settings() -> Settings:
    return Settings(
        db_path=Path(os.environ.get("DASHBOARD_DB_PATH", DEFAULT_DB_PATH)),
        demo_service_url=os.environ.get("DEMO_SERVICE_URL", "").rstrip("/"),
        probe_timeout_seconds=float(os.environ.get("DASHBOARD_PROBE_TIMEOUT", "2.0")),
        recent_limit=int(os.environ.get("DASHBOARD_RECENT_LIMIT", "20")),
    )
