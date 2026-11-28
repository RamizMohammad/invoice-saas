"""
FastAPI dependencies that authenticate a request and fix its tenant.

Every other module (invoices, public API) imports these; the
account module owns identity.

    CurrentUser    dashboard routes: `Authorization: Bearer <JWT>`
    CurrentApiKey  public developer API: `X-API-Key: ep_...` (or Bearer ep_...)
    require_roles  narrows CurrentUser to roles, e.g. owners and admins

Each one, once it knows the tenant, writes it into RequestContext (so every
log line carries tenant=) and applies the per-tenant rate limit.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from src.common.auth.api_keys import KEY_PREFIX, parse_prefix, verify_api_key
from src.common.auth.principal import AuthMethod, Principal, Role
from src.common.auth.tokens import TokenService
from src.common.context.request_context import RequestContext
from src.common.db.repository import utcnow
from src.common.errors.exceptions import ForbiddenError, UnauthorizedError
from src.common.ratelimit import RateLimiter
from src.common.resources import Resources, get_resources
from src.platform.account.repositories.api_key_repository import ApiKeyRepository
from src.platform.account.repositories.tenant_repository import TenantRepository, TenantStatus

_bearer = HTTPBearer(auto_error=False)
_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

ResourcesDep = Annotated[Resources, Depends(get_resources)]


def get_token_service(resources: ResourcesDep) -> TokenService:
    return TokenService(resources.settings.auth)


def get_rate_limiter(resources: ResourcesDep) -> RateLimiter:
    return RateLimiter(resources.queue.pool, enabled=resources.settings.rate_limit.enabled)


async def _enter_tenant(principal: Principal, resources: Resources, limiter: RateLimiter) -> Principal:
    RequestContext.set_tenant_id(principal.tenant_id)
    await limiter.enforce("tenant", principal.tenant_id, resources.settings.rate_limit.requests_per_minute)
    return principal


async def get_current_user(
    resources: ResourcesDep,
    tokens: Annotated[TokenService, Depends(get_token_service)],
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Principal:
    if credentials is None:
        raise UnauthorizedError(headers={"WWW-Authenticate": "Bearer"})
    claims = tokens.decode_access_token(credentials.credentials)
    try:
        role = Role(claims.role)
    except ValueError as exc:
        raise UnauthorizedError("Access token is invalid.") from exc
    # A JWT is trusted until it expires (15 minutes by default), so a suspended
    # tenant or removed user loses access within one token lifetime.
    principal = Principal(tenant_id=claims.tenant_id, user_id=claims.user_id, role=role, method=AuthMethod.USER)
    return await _enter_tenant(principal, resources, limiter)


async def get_current_api_key(
    resources: ResourcesDep,
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    header_key: Annotated[str | None, Depends(_api_key_header)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Principal:
    key = header_key
    if key is None and credentials is not None and credentials.credentials.startswith(f"{KEY_PREFIX}_"):
        key = credentials.credentials
    if not key:
        raise UnauthorizedError("An API key is required (X-API-Key header).")

    invalid = UnauthorizedError("API key is invalid or revoked.")
    prefix = parse_prefix(key)
    if prefix is None:
        raise invalid

    database = resources.mongo.database
    keys = ApiKeyRepository(database)
    record = await keys.find_by_prefix(prefix)
    pepper = resources.settings.auth.api_key_pepper.get_secret_value()
    if record is None or record["revoked_at"] is not None or not verify_api_key(key, record["key_hash"], pepper):
        raise invalid

    tenant = await TenantRepository(database).get(record["tenant_id"])
    if tenant is None or tenant["status"] != TenantStatus.ACTIVE:
        raise ForbiddenError("This account is not active.")

    await keys.touch_last_used(record["tenant_id"], record["_id"], older_than=utcnow() - timedelta(minutes=1))
    principal = Principal(
        tenant_id=record["tenant_id"], api_key_id=record["_id"], role=Role.MEMBER, method=AuthMethod.API_KEY
    )
    return await _enter_tenant(principal, resources, limiter)


CurrentUser = Annotated[Principal, Depends(get_current_user)]
CurrentApiKey = Annotated[Principal, Depends(get_current_api_key)]


def require_roles(*roles: Role) -> Callable[..., Awaitable[Principal]]:
    allowed = frozenset(roles)

    async def _check(principal: CurrentUser) -> Principal:
        if principal.role not in allowed:
            raise ForbiddenError("Your role does not allow this action.")
        return principal

    return _check


async def limit_auth_attempts(
    request: Request,
    resources: ResourcesDep,
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
) -> None:
    """Per-IP limit on signup, login and refresh, against credential guessing."""
    client = request.client.host if request.client else "unknown"
    await limiter.enforce("auth-ip", client, resources.settings.rate_limit.auth_requests_per_minute)
