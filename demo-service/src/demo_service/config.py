"""Runtime configuration, sourced entirely from the environment.

Kept as a single explicit Settings object rather than scattered os.environ
calls so the three demo modes are declared in one place. See
docs/reliability-decisions.md for what each mode is meant to demonstrate.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

Mode = Literal["healthy", "broken-readiness", "degraded"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(case_sensitive=False, extra="ignore")

    mode: Mode = "healthy"

    # Reported by GET /api/version. Built images set this to the commit SHA
    # at build time; local runs default to "dev".
    app_version: str = "dev"

    log_level: str = "INFO"
    port: int = 8000

    # degraded mode only, ignored otherwise. See demo_service.degraded.
    degraded_fail_every_n: int = 3
    degraded_latency_ms: int = 800


@lru_cache
def get_settings() -> Settings:
    return Settings()
