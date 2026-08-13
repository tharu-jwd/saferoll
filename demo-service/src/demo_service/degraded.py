"""Deliberate, deterministic failure injection for MODE=degraded.

This is the mechanism behind the "degraded" demo scenario: the process
stays alive, readiness keeps passing, but a predictable fraction of
requests are slow or fail outright. It exists to demonstrate that
Kubernetes health checks do not catch every bad release - see
docs/adr/0002-readiness-liveness-semantics.md.

Deliberately not `random`: a fixed counter means the same demo run
produces the same failure pattern every time, which matters for a live
walkthrough.
"""

from __future__ import annotations

import itertools
import time

from demo_service.config import Settings


class DegradedFailure(Exception):
    """Raised for a request that MODE=degraded has decided should fail."""

    def __init__(self, request_number: int) -> None:
        self.request_number = request_number
        super().__init__(f"deliberate degraded-mode failure on request #{request_number}")


class DegradedController:
    """Applies latency and periodic failure to whichever routes call it.

    Only routes representing real traffic (the "business" endpoints) call
    `maybe_degrade`. Health and metrics endpoints never do - a probe that
    is itself slowed or failed by the thing it's supposed to detect would
    defeat the point of the demo.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._counter = itertools.count(1)

    def maybe_degrade(self) -> None:
        if self._settings.mode != "degraded":
            return

        request_number = next(self._counter)

        if self._settings.degraded_latency_ms > 0:
            time.sleep(self._settings.degraded_latency_ms / 1000)

        if request_number % self._settings.degraded_fail_every_n == 0:
            raise DegradedFailure(request_number)
