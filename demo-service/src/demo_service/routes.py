"""HTTP routes.

Health and business concerns are kept visibly separate:

* /health/live and /health/ready exist purely for Kubernetes probes and
  never call into DegradedController - a probe that degrades along with
  the thing it's checking would defeat the point.
* /, /api/version and /api/roll are the "business" endpoints. /api/roll
  is the one representative endpoint that carries real request volume in
  the demo, so it's what degraded mode acts on and what the smoke test
  exercises.
"""

from __future__ import annotations

import random

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter()


@router.get("/")
def root(request: Request) -> dict[str, str]:
    settings = request.app.state.settings
    request.app.state.degraded_controller.maybe_degrade()
    return {
        "service": "demo-service",
        "version": settings.app_version,
        "mode": settings.mode,
    }


@router.get("/health/live")
def live() -> dict[str, str]:
    # Liveness answers one question: is the process fundamentally broken
    # and does it need to be killed and restarted? Almost always "no" -
    # see docs/adr/0002-readiness-liveness-semantics.md for why this stays
    # conservative even in degraded mode.
    return {"status": "alive"}


@router.get("/health/ready")
def ready(request: Request) -> JSONResponse:
    if not request.app.state.is_ready():
        return JSONResponse(
            status_code=503,
            content={"status": "not-ready", "mode": request.app.state.settings.mode},
        )
    return JSONResponse(status_code=200, content={"status": "ready"})


@router.get("/api/version")
def version(request: Request) -> dict[str, str]:
    settings = request.app.state.settings
    return {"version": settings.app_version, "mode": settings.mode}


@router.get("/api/roll")
def roll(request: Request) -> dict[str, int]:
    request.app.state.degraded_controller.maybe_degrade()
    return {"roll": random.randint(1, 6)}
