from demo_service.config import Settings


def test_defaults_are_healthy_mode() -> None:
    settings = Settings()
    assert settings.mode == "healthy"
    assert settings.app_version == "dev"


def test_reads_mode_from_env(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("MODE", "degraded")
    monkeypatch.setenv("APP_VERSION", "abc1234")
    settings = Settings()
    assert settings.mode == "degraded"
    assert settings.app_version == "abc1234"
