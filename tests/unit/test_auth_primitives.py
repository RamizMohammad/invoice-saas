from __future__ import annotations

import pytest
from pydantic import SecretStr

from src.common.auth.api_keys import generate_api_key, hash_api_key, parse_prefix, verify_api_key
from src.common.auth.passwords import hash_password, verify_password
from src.common.auth.tokens import TokenService
from src.common.config.settings import AppSettings, AuthSettings, Environment, Settings
from src.common.db.repository import TenantScopedRepository
from src.common.errors.exceptions import UnauthorizedError


async def test_password_round_trip_and_unknown_user():
    hashed = await hash_password("correct-horse-battery")
    assert hashed.startswith("$argon2id$")
    assert await verify_password(hashed, "correct-horse-battery")
    assert not await verify_password(hashed, "wrong")
    assert not await verify_password(None, "anything")


def test_api_key_format_and_verification():
    generated = generate_api_key()
    assert parse_prefix(generated.key) == generated.prefix
    stored = hash_api_key(generated.key, "pepper")
    assert verify_api_key(generated.key, stored, "pepper")
    assert not verify_api_key(generated.key, stored, "other-pepper")
    assert parse_prefix("ep_short_x") is None


def test_access_token_round_trip_and_rejections():
    service = TokenService(AuthSettings())
    issued = service.issue_access_token(user_id="usr_1", tenant_id="ten_1", role="owner")
    claims = service.decode_access_token(issued.token)
    assert (claims.user_id, claims.tenant_id, claims.role) == ("usr_1", "ten_1", "owner")

    other = TokenService(AuthSettings(jwt_secret=SecretStr("x" * 40)))
    with pytest.raises(UnauthorizedError):
        other.decode_access_token(issued.token)

    expired = TokenService(AuthSettings(access_token_ttl_seconds=-1)).issue_access_token(
        user_id="u", tenant_id="t", role="owner"
    )
    with pytest.raises(UnauthorizedError, match="expired"):
        service.decode_access_token(expired.token)


def test_scope_refuses_missing_or_conflicting_tenant():
    assert TenantScopedRepository._scope("ten_1", {"x": 1}) == {"x": 1, "tenant_id": "ten_1"}
    with pytest.raises(ValueError):
        TenantScopedRepository._scope("", {"x": 1})
    with pytest.raises(ValueError):
        TenantScopedRepository._scope("ten_1", {"tenant_id": "ten_2"})


def test_production_refuses_development_secrets():
    with pytest.raises(ValueError, match="AUTH__JWT_SECRET"):
        Settings(_env_file=None, app=AppSettings(environment=Environment.PRODUCTION))
    Settings(
        _env_file=None,
        app=AppSettings(environment=Environment.PRODUCTION),
        auth=AuthSettings(jwt_secret=SecretStr("a" * 48), api_key_pepper=SecretStr("b" * 48)),
    )
