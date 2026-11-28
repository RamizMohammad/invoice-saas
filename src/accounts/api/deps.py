"""
FastAPI dependencies for the accounts app.

    CurrentCaller      `Authorization: Bearer <access token>`; reads the user and
                       their account from the database on every request
    limit_auth_attempts  per-IP limit on signup, login and refresh
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.accounts.models.roles import AccountStatus
from src.accounts.repositories.account_repository import AccountRepository
from src.accounts.repositories.owned_extraction_repository import OwnedExtractionRepository
from src.accounts.repositories.refresh_token_repository import RefreshTokenRepository
from src.accounts.repositories.user_repository import UserRepository
from src.accounts.resources import AccountsResources, get_accounts_resources
from src.accounts.security.ratelimit import RateLimiter
from src.accounts.security.tokens import TokenService
from src.accounts.services.auth_service import AuthService
from src.accounts.services.extraction_access import ExtractionAccessService
from src.accounts.services.member_service import Caller, MemberService
from src.common.errors.exceptions import ForbiddenError, UnauthorizedError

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
    )


def get_member_service(resources: ResourcesDep) -> MemberService:
    database = resources.database
    return MemberService(
        settings=resources.settings.auth,
        accounts=AccountRepository(database),
        users=UserRepository(database),
        refresh_tokens=RefreshTokenRepository(database),
    )


def get_extraction_access(resources: ResourcesDep) -> ExtractionAccessService:
    return ExtractionAccessService(owned=OwnedExtractionRepository(resources.database), client=resources.extraction)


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


async def limit_auth_attempts(request: Request, resources: ResourcesDep) -> None:
    settings = resources.settings.rate_limit
    client = request.client.host if request.client else "unknown"
    limiter = RateLimiter(resources.redis, enabled=settings.enabled)
    await limiter.enforce("auth-ip", client, settings.auth_requests_per_minute)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
MemberServiceDep = Annotated[MemberService, Depends(get_member_service)]
CurrentCaller = Annotated[Caller, Depends(get_caller)]
ExtractionAccessDep = Annotated[ExtractionAccessService, Depends(get_extraction_access)]
