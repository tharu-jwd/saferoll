"""Application factory.

`create_app` takes an optional Settings so tests can build an app for a
specific mode without touching process environment variables. The
module-level `app` below is what actually runs in the container, built
from the process environment.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from demo_service.config import Settings, get_settings
from demo_service.degraded import DegradedController, DegradedFailure
from demo_service.logging import configure_logging
from demo_service.metrics import APP_INFO, instrument_app
from demo_service.routes import router


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.started = True
        APP_INFO.labels(version=settings.app_version, mode=settings.mode).set(1)
        yield

    app = FastAPI(title="demo-service", lifespan=lifespan)
    app.state.settings = settings
    app.state.started = False
    app.state.degraded_controller = DegradedController(settings)

    def is_ready() -> bool:
        # broken-readiness never reports ready, regardless of how long the
        # process has been up - that's the whole point of the mode.
        if settings.mode == "broken-readiness":
            return False
        return bool(app.state.started)

    app.state.is_ready = is_ready

    instrument_app(app)
    app.include_router(router)

    @app.exception_handler(DegradedFailure)
    async def handle_degraded_failure(request: Request, exc: DegradedFailure) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={"error": "internal_error", "detail": str(exc)},
        )

    return app


app = create_app()
