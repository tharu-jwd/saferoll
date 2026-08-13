"""Application factory for the dashboard.

Two pages, server-rendered. No client-side framework and no JSON API for a
browser to call: everything on screen comes from one SQLite file and one
health probe, and rendering that on the server is less code than any
alternative. The spec asks for something that looks like an internal
engineering tool, and internal tools are allowed to be HTML.

Read-only in the strong sense - there is no route here that writes anything,
and the store enforces it at the driver level. Nothing about a deployment
can be changed from this UI, which is what makes it safe to leave running
during a demo.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from saferoll_dashboard import timeline
from saferoll_dashboard.config import Settings, load_settings
from saferoll_dashboard.health import probe
from saferoll_dashboard.store import DeploymentStore, HistoryUnavailable

PACKAGE_DIR = Path(__file__).parent
TEMPLATE_DIR = PACKAGE_DIR / "templates"
STATIC_DIR = PACKAGE_DIR / "static"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    store = DeploymentStore(settings.db_path)

    app = FastAPI(title="SafeRoll dashboard", docs_url=None, redoc_url=None)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    templates = Jinja2Templates(directory=TEMPLATE_DIR)
    templates.env.filters["timestamp"] = timeline.format_timestamp
    templates.env.globals["status_tone"] = timeline.status_tone
    templates.env.globals["status_label"] = timeline.status_label
    templates.env.globals["duration"] = timeline.format_duration

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request) -> HTMLResponse:
        health = probe(settings.demo_service_url, settings.probe_timeout_seconds)
        try:
            deployments = store.recent(settings.recent_limit)
            current = store.current()
        except HistoryUnavailable as exc:
            return templates.TemplateResponse(
                request=request,
                name="empty.html",
                context={"reason": str(exc), "db_path": store.db_path},
            )

        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                "deployments": deployments,
                "current": current,
                "health": health,
            },
        )

    @app.get("/deployments/{deployment_id}", response_class=HTMLResponse)
    def detail(request: Request, deployment_id: int) -> HTMLResponse:
        try:
            deployment = store.get(deployment_id)
            events = store.events(deployment_id) if deployment else []
        except HistoryUnavailable as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        if deployment is None:
            raise HTTPException(status_code=404, detail=f"no deployment #{deployment_id}")

        steps = [
            timeline.TimelineStep(
                label=timeline.label_for(event.name),
                detail=event.detail,
                at=event.at,
                tone=timeline.tone_for(event.name),
            )
            for event in events
        ]

        return templates.TemplateResponse(
            request=request,
            name="detail.html",
            context={"deployment": deployment, "steps": steps},
        )

    return app


app = create_app()
