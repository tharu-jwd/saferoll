"""Prometheus instrumentation.

Four signals, on purpose: request count, latency, error count, and a
static version/mode gauge. That's enough to build the Grafana panels this
project needs (rate, errors, latency, "what's actually deployed") without
turning this into a general-purpose metrics library.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total HTTP requests received",
    ["method", "path", "status"],
)

REQUEST_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "path"],
)

ERROR_COUNT = Counter(
    "http_errors_total",
    "Total HTTP responses with a 5xx status",
    ["method", "path"],
)

APP_INFO = Gauge(
    "app_info",
    "Always 1; labels carry the deployed version and mode",
    ["version", "mode"],
)

Handler = Callable[[Request], Awaitable[Response]]


def instrument_app(app: FastAPI) -> None:
    @app.middleware("http")
    async def track_metrics(request: Request, call_next: Handler) -> Response:
        # Scraping /metrics is infrastructure, not application traffic -
        # counting it would make the app's own dashboards noisier for no
        # benefit.
        if request.url.path == "/metrics":
            return await call_next(request)

        start = time.perf_counter()
        response = await call_next(request)
        duration = time.perf_counter() - start

        path = request.url.path
        REQUEST_COUNT.labels(request.method, path, str(response.status_code)).inc()
        REQUEST_LATENCY.labels(request.method, path).observe(duration)
        if response.status_code >= 500:
            ERROR_COUNT.labels(request.method, path).inc()

        return response

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
