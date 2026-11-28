from __future__ import annotations

import pytest
from pydantic import SecretStr

from src.accounts.security.passwords import hash_password, verify_password
from src.accounts.security.tokens import TokenService, hash_refresh_token
from src.accounts.settings import AccountsAppSettings, AccountsSettings, AuthSettings, ExtractionServiceSettings
from src.common.config.settings import Environment
from src.common.errors.exceptions import UnauthorizedError


async def test_password_round_trip_and_unknown_user():
    hashed = await hash_password("correct-horse-battery")
    assert hashed.startswith("$argon2id$")
    assert await verify_password(hashed, "correct-horse-battery")
    assert not await verify_password(hashed, "wrong")
    assert not await verify_password(None, "anything")


def test_access_token_round_trip_and_rejections():
    service = TokenService(AuthSettings())
    issued = service.issue_access_token("usr_1")
    assert service.decode_access_token(issued.token) == "usr_1"

    other = TokenService(AuthSettings(jwt_secret=SecretStr("x" * 40)))
    with pytest.raises(UnauthorizedError):
        other.decode_access_token(issued.token)

    expired = TokenService(AuthSettings(access_token_ttl_seconds=-1)).issue_access_token("usr_1")
    with pytest.raises(UnauthorizedError, match="expired"):
        service.decode_access_token(expired.token)


def test_refresh_tokens_are_random_and_stored_hashed():
    service = TokenService(AuthSettings())
    token, stored, _ = service.new_refresh_token()
    assert stored == hash_refresh_token(token) != token
    assert service.new_refresh_token()[0] != token


def test_production_refuses_the_development_secret():
    production = AccountsAppSettings(environment=Environment.PRODUCTION)
    with pytest.raises(ValueError, match="ACCOUNTS_AUTH__JWT_SECRET"):
        AccountsSettings(_env_file=None, app=production)
    secret = AuthSettings(jwt_secret=SecretStr("a" * 48), api_key_pepper=SecretStr("p" * 48))
    with pytest.raises(ValueError, match="ACCOUNTS_AUTH__API_KEY_PEPPER"):
        AccountsSettings(_env_file=None, app=production, auth=AuthSettings(jwt_secret=SecretStr("a" * 48)))
    with pytest.raises(ValueError, match="ACCOUNTS_EXTRACTION__API_KEY"):
        AccountsSettings(_env_file=None, app=production, auth=secret)
    AccountsSettings(
        _env_file=None,
        app=production,
        auth=secret,
        extraction=ExtractionServiceSettings(api_key=SecretStr("k" * 40)),
    )


def test_settings_read_their_own_prefix(monkeypatch):
    monkeypatch.setenv("DATABASE__NAME", "extraction_db")
    monkeypatch.setenv("ACCOUNTS_DATABASE__HOST", "accounts-host")
    monkeypatch.setenv("ACCOUNTS_DATABASE__PASSWORD", "accounts-pass")
    settings = AccountsSettings(_env_file=None)
    assert settings.database.host == "accounts-host"
    assert settings.database.password.get_secret_value() == "accounts-pass"
    assert settings.database.name == "accounts"
