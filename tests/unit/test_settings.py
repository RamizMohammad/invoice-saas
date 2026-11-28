from __future__ import annotations

from src.common.config.settings import Settings, StorageBackendKind


def test_nested_settings_read_from_environment(monkeypatch):
    monkeypatch.setenv("MONGO__DATABASE", "tenant_test_db")
    monkeypatch.setenv("STORAGE__BACKEND", "s3")
    monkeypatch.setenv("APP__CORS_ORIGINS", '["https://app.example.com"]')

    settings = Settings(_env_file=None)

    assert settings.mongo.database == "tenant_test_db"
    assert settings.storage.backend is StorageBackendKind.S3
    assert settings.app.cors_origins == ["https://app.example.com"]


def test_secrets_are_not_printed():
    settings = Settings(_env_file=None)
    assert "mongodb://" not in repr(settings.mongo)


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
