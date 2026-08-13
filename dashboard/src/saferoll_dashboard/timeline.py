"""Turn the raw event log into the timeline the detail view renders.

record_event.py stores machine-readable names; this maps them to labels and
a tone the stylesheet can colour. Unknown names still render, using the raw
name - a timeline that silently dropped events it didn't recognise would be
actively misleading in exactly the situation you'd be reading it: working
out what a deploy did when something went wrong.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

LABELS = {
    "build_passed": "Build passed",
    "deployment_started": "Deployment started",
    "rollout_completed": "Kubernetes rollout completed",
    "rollout_failed": "Kubernetes rollout failed",
    "smoke_checks_passed": "Smoke checks passed",
    "smoke_checks_failed": "Smoke checks failed",
    "rollback_initiated": "Rollback initiated",
    "rollback_unavailable": "No previous version to roll back to",
    "previous_version_restored": "Previous version restored",
    "status:deploying": "Deployment in progress",
    "status:healthy": "Recorded as healthy",
    "status:failed": "Recorded as failed",
    "status:rolled_back": "Recorded as rolled back",
}

# Anything not listed is "neutral" - a step that happened, with no claim
# about whether it was good news.
TONES = {
    "build_passed": "ok",
    "rollout_completed": "ok",
    "smoke_checks_passed": "ok",
    "previous_version_restored": "ok",
    "status:healthy": "ok",
    "rollout_failed": "bad",
    "smoke_checks_failed": "bad",
    "rollback_unavailable": "bad",
    "status:failed": "bad",
    "rollback_initiated": "warn",
    "status:rolled_back": "warn",
}

STATUS_TONES = {
    "deploying": "neutral",
    "healthy": "ok",
    "failed": "bad",
    "rolled_back": "warn",
}


@dataclass(frozen=True)
class TimelineStep:
    label: str
    detail: str | None
    at: str
    tone: str


def label_for(event_name: str) -> str:
    return LABELS.get(event_name, event_name)


def tone_for(event_name: str) -> str:
    return TONES.get(event_name, "neutral")


def status_tone(status: str) -> str:
    return STATUS_TONES.get(status, "neutral")


def status_label(status: str) -> str:
    return status.replace("_", " ")


def _parse(timestamp: str) -> datetime | None:
    try:
        return datetime.fromisoformat(timestamp)
    except ValueError:
        return None


def format_timestamp(timestamp: str | None) -> str:
    """Render an ISO timestamp for a dense table.

    Falls back to the raw string rather than raising: a timestamp this code
    can't parse is still information, and a dashboard that 500s because one
    row is odd is worse than one showing an ugly cell.
    """
    if timestamp is None:
        return "-"
    parsed = _parse(timestamp)
    if parsed is None:
        return timestamp
    return parsed.strftime("%Y-%m-%d %H:%M:%S UTC")


def format_duration(started_at: str, completed_at: str | None) -> str:
    if completed_at is None:
        return "-"
    start, end = _parse(started_at), _parse(completed_at)
    if start is None or end is None:
        return "-"
    seconds = int((end - start).total_seconds())
    if seconds < 60:
        return f"{seconds}s"
    return f"{seconds // 60}m {seconds % 60}s"
