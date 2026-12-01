from __future__ import annotations

from src.common.config.settings import Settings, StorageBackendKind


def test_nested_settings_read_from_environment(monkeypatch):
    monkeypatch.setenv("DATABASE__NAME", "extraction_test")
    monkeypatch.setenv("DATABASE__PASSWORD", "s3cret/with@chars")
    monkeypatch.setenv("REDIS__HOST", "cache.internal")
    monkeypatch.setenv("REDIS__PASSWORD", "redis-pass")
    monkeypatch.setenv("STORAGE__BACKEND", "pixelvault")
    monkeypatch.setenv("STORAGE__PIXELVAULT_URL", "http://pixelvault:8006")
    monkeypatch.setenv("APP__CORS_ORIGINS", '["https://app.example.com"]')

    settings = Settings(_env_file=None)

    assert settings.database.name == "extraction_test"
    url = settings.database.url()
    assert (url.database, url.password) == ("extraction_test", "s3cret/with@chars")
    assert settings.redis.url == "redis://:redis-pass@cache.internal:6379/0"
    assert settings.storage.backend is StorageBackendKind.PIXELVAULT
    assert settings.app.cors_origins == ["https://app.example.com"]


def test_secrets_are_not_printed():
    settings = Settings(_env_file=None)
    assert "postgres" not in repr(settings.database.password)
    assert "***" in repr(settings.database.url())


def test_production_needs_an_api_key():
    import pytest
    from pydantic import SecretStr

    from src.common.config.settings import ApiSettings, AppSettings, Environment

    with pytest.raises(ValueError, match="API__KEY"):
        Settings(_env_file=None, app=AppSettings(environment=Environment.PRODUCTION))
    settings = Settings(
        _env_file=None,
        app=AppSettings(environment=Environment.PRODUCTION),
        api=ApiSettings(key=SecretStr("k" * 32)),
    )
    assert settings.api.key is not None
