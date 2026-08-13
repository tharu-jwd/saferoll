"""Probe tests against a real socket.

A stub HTTP server rather than a mocked urlopen: the thing worth testing is
that a 503 from /health/ready is read as "not ready" instead of raising, and
mocking out the transport would mock out exactly that behaviour.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from saferoll_dashboard.health import probe


class StubHandler(BaseHTTPRequestHandler):
    ready_status = 200
    serve_version = True

    def do_GET(self) -> None:  # noqa: N802 - name fixed by BaseHTTPRequestHandler
        if self.path == "/health/ready":
            body = {"status": "ready" if self.ready_status == 200 else "not-ready"}
            self._respond(self.ready_status, body)
        elif self.path == "/api/version" and self.serve_version:
            self._respond(200, {"version": "sha-abc123", "mode": "healthy"})
        else:
            self._respond(404, {"error": "not found"})

    def _respond(self, status: int, body: dict[str, str]) -> None:
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def stub_service() -> Iterator[str]:
    server = HTTPServer(("127.0.0.1", 0), StubHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_no_url_configured_is_not_an_error() -> None:
    health = probe("", timeout=0.5)
    assert not health.configured
    assert health.tone == "neutral"
    assert health.label == "not probed"


def test_unreachable_service_is_reported_not_raised() -> None:
    health = probe("http://127.0.0.1:1", timeout=0.5)
    assert health.configured
    assert not health.reachable
    assert health.tone == "bad"


def test_ready_service_reports_its_version(stub_service: str) -> None:
    StubHandler.ready_status = 200
    StubHandler.serve_version = True
    health = probe(stub_service, timeout=2.0)
    assert health.reachable
    assert health.ready
    assert health.version == "sha-abc123"
    assert health.mode == "healthy"
    assert health.tone == "ok"


def test_a_503_readiness_response_means_not_ready(stub_service: str) -> None:
    """This is the broken-readiness mode as the dashboard sees it."""
    StubHandler.ready_status = 503
    StubHandler.serve_version = True
    try:
        health = probe(stub_service, timeout=2.0)
    finally:
        StubHandler.ready_status = 200
    assert health.reachable
    assert not health.ready
    assert health.label == "not ready"
    assert health.tone == "bad"


def test_a_missing_version_endpoint_still_yields_a_usable_probe(stub_service: str) -> None:
    StubHandler.ready_status = 200
    StubHandler.serve_version = False
    try:
        health = probe(stub_service, timeout=2.0)
    finally:
        StubHandler.serve_version = True
    assert health.ready
    assert health.version is None
    assert health.tone == "ok"
