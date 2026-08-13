"""Live health probe against the running demo-service.

The history file records what each deploy *concluded*. It cannot say whether
the service is healthy right now - a pod could have started crash-looping in
the hour since the last deploy finished, and a dashboard that reported
"healthy" on that basis would be telling you about the past while implying
the present. So current health is measured, not inferred, and the two are
shown as separate things in the UI.

stdlib urllib rather than an HTTP client dependency, for the same reason
scripts/smoke_test.py does it: two requests against fixed URLs don't justify
one. It blocks, so the route handlers that call it are sync `def` - FastAPI
runs those in a threadpool instead of stalling the event loop.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass


@dataclass(frozen=True)
class ServiceHealth:
    configured: bool
    reachable: bool
    ready: bool
    version: str | None
    mode: str | None
    detail: str

    @property
    def tone(self) -> str:
        if not self.configured:
            return "neutral"
        if not self.reachable:
            return "bad"
        return "ok" if self.ready else "bad"

    @property
    def label(self) -> str:
        if not self.configured:
            return "not probed"
        if not self.reachable:
            return "unreachable"
        return "ready" if self.ready else "not ready"


_UNCONFIGURED = ServiceHealth(
    configured=False,
    reachable=False,
    ready=False,
    version=None,
    mode=None,
    detail="set DEMO_SERVICE_URL to probe the running service",
)


def _get_json(url: str, timeout: float) -> tuple[int, dict[str, str]]:
    request = urllib.request.Request(url, method="GET")  # noqa: S310 - fixed http(s) URLs only
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            status, body = response.status, response.read()
    except urllib.error.HTTPError as exc:
        # A 503 from /health/ready is a valid answer ("not ready"), not a
        # transport failure, so it has to be read rather than raised past.
        status, body = exc.code, exc.read()
    except (urllib.error.URLError, TimeoutError) as exc:
        raise ConnectionError(f"could not reach {url}: {exc}") from exc

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return status, {}
    if not isinstance(payload, dict):
        return status, {}
    return status, {str(k): str(v) for k, v in payload.items()}


def probe(base_url: str, timeout: float) -> ServiceHealth:
    if not base_url:
        return _UNCONFIGURED

    try:
        ready_status, _ = _get_json(f"{base_url}/health/ready", timeout)
    except ConnectionError as exc:
        return ServiceHealth(
            configured=True,
            reachable=False,
            ready=False,
            version=None,
            mode=None,
            detail=str(exc),
        )

    ready = ready_status == 200

    # Version is a second request because /health/ready deliberately doesn't
    # report it - probes stay minimal. If readiness answered, this normally
    # will too, but it's allowed to fail without making the whole probe
    # useless: "ready but version unknown" is still worth showing.
    version: str | None = None
    mode: str | None = None
    try:
        version_status, payload = _get_json(f"{base_url}/api/version", timeout)
        if version_status == 200:
            version = payload.get("version")
            mode = payload.get("mode")
    except ConnectionError:
        pass

    return ServiceHealth(
        configured=True,
        reachable=True,
        ready=ready,
        version=version,
        mode=mode,
        detail=f"GET /health/ready returned {ready_status}",
    )
