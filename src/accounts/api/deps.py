"""
FastAPI dependencies for the accounts app.

    CurrentCaller        dashboard: `Authorization: Bearer <access token>`; reads the
                         user and their account from the database on every request
    ApiKeyCaller         customer API: `X-API-Key: ep_...`; the key's account, with a
                         per-key rate limit
    limit_auth_attempts  per-IP limit on signup, login and refresh
"""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from src.accounts.models.roles import AccountStatus
from src.accounts.repositories.account_repository import AccountRepository
from src.accounts.repositories.api_key_repository import ApiKeyRepository
from src.accounts.repositories.billing_event_repository import BillingEventRepository
from src.accounts.repositories.owned_extraction_repository import OwnedExtractionRepository
from src.accounts.repositories.refresh_token_repository import RefreshTokenRepository
from src.accounts.repositories.usage_repository import UsageRepository
from src.accounts.repositories.user_repository import UserRepository
from src.accounts.resources import AccountsResources, get_accounts_resources
from src.accounts.security.api_keys import parse_prefix, verify_api_key
from src.accounts.security.ratelimit import RateLimiter
from src.accounts.security.tokens import TokenService
from src.accounts.services.api_key_service import ApiKeyService
from src.accounts.services.auth_service import AuthService
from src.accounts.services.billing_service import BillingService
from src.accounts.services.extraction_access import ExtractionAccessService
from src.accounts.services.member_service import Caller, MemberService
from src.accounts.services.usage_service import UsageService
from src.db.repository import utcnow
from src.utils.errors import ForbiddenError, UnauthorizedError

_bearer = HTTPBearer(auto_error=False)

ResourcesDep = Annotated[AccountsResources, Depends(get_accounts_resources)]


def get_auth_service(resources: ResourcesDep) -> AuthService:
    database = resources.database
    return AuthService(
        settings=resources.settings.auth,
        tokens=TokenService(resources.settings.auth),
        accounts=AccountRepository(database),
        users=UserRepository(database),
        refresh_tokens=RefreshTokenRepository(database),
        default_plan=resources.settings.plans.default,
    )


def get_member_service(resources: ResourcesDep) -> MemberService:
    database = resources.database
    return MemberService(
        settings=resources.settings.auth,
        accounts=AccountRepository(database),
        users=UserRepository(database),
        refresh_tokens=RefreshTokenRepository(database),
    )


def get_usage_service(resources: ResourcesDep) -> UsageService:
    return UsageService(repository=UsageRepository(resources.database), plans=resources.settings.plans)


def get_extraction_access(resources: ResourcesDep) -> ExtractionAccessService:
    return ExtractionAccessService(
        owned=OwnedExtractionRepository(resources.database),
        client=resources.extraction,
        usage=get_usage_service(resources),
    )


def get_billing_service(resources: ResourcesDep) -> BillingService:
    return BillingService(
        settings=resources.settings.razorpay,
        plans=resources.settings.plans,
        accounts=AccountRepository(resources.database),
        events=BillingEventRepository(resources.database),
        client=resources.razorpay,
    )


def get_api_key_service(resources: ResourcesDep) -> ApiKeyService:
    return ApiKeyService(
        repository=ApiKeyRepository(resources.database),
        pepper=resources.settings.auth.api_key_pepper.get_secret_value(),
    )


async def get_caller(
    resources: ResourcesDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Caller:
    if credentials is None:
        raise UnauthorizedError(headers={"WWW-Authenticate": "Bearer"})
    user_id = TokenService(resources.settings.auth).decode_access_token(credentials.credentials)

    database = resources.database
    user = await UserRepository(database).get(user_id)
    if user is None:
        raise UnauthorizedError("This user no longer exists.")
    account = await AccountRepository(database).get(user["account_id"])
    if account is None or account["status"] != AccountStatus.ACTIVE:
        raise ForbiddenError("This account is not active.")
    return Caller(user=user, account=account)


_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def get_api_key_caller(
    resources: ResourcesDep, key: Annotated[str | None, Depends(_api_key_header)] = None
) -> Caller:
    if not key:
        raise UnauthorizedError("An API key is required (X-API-Key header).")
    invalid = UnauthorizedError("API key is invalid or revoked.")
    prefix = parse_prefix(key)
    if prefix is None:
        raise invalid

    database = resources.database
    keys = ApiKeyRepository(database)
    record = await keys.find_by_prefix(prefix)
    pepper = resources.settings.auth.api_key_pepper.get_secret_value()
    if record is None or record["revoked_at"] is not None or not verify_api_key(key, record["key_hash"], pepper):
        raise invalid
    account = await AccountRepository(database).get(record["account_id"])
    if account is None or account["status"] != AccountStatus.ACTIVE:
        raise ForbiddenError("This account is not active.")

    limits = resources.settings.rate_limit
    limiter = RateLimiter(resources.redis, enabled=limits.enabled)
    await limiter.enforce("api-key", record["id"], limits.api_requests_per_minute)
    await keys.touch_last_used(record["id"], older_than=utcnow() - timedelta(minutes=1))
    return Caller(account=account, api_key=record)


async def limit_auth_attempts(request: Request, resources: ResourcesDep) -> None:
    settings = resources.settings.rate_limit
    client = request.client.host if request.client else "unknown"
    limiter = RateLimiter(resources.redis, enabled=settings.enabled)
    await limiter.enforce("auth-ip", client, settings.auth_requests_per_minute)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
MemberServiceDep = Annotated[MemberService, Depends(get_member_service)]
CurrentCaller = Annotated[Caller, Depends(get_caller)]
ApiKeyCaller = Annotated[Caller, Depends(get_api_key_caller)]
UsageServiceDep = Annotated[UsageService, Depends(get_usage_service)]
ApiKeyServiceDep = Annotated[ApiKeyService, Depends(get_api_key_service)]
BillingServiceDep = Annotated[BillingService, Depends(get_billing_service)]
ExtractionAccessDep = Annotated[ExtractionAccessService, Depends(get_extraction_access)]
