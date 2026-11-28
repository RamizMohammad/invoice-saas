"""
Account routes:

    POST   /api/auth/signup        create a tenant and its owner, return tokens
    POST   /api/auth/login
    POST   /api/auth/refresh       rotate the refresh token
    POST   /api/auth/logout        revoke a refresh token
    GET    /api/me                 current user, tenant, plan and usage
    GET    /api/api-keys
    POST   /api/api-keys           owners and admins; the key is shown once
    DELETE /api/api-keys/{key_id}  owners and admins
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from src.common.auth.principal import Principal, Role
from src.common.auth.tokens import TokenService
from src.platform.account.dependencies import CurrentUser, ResourcesDep, limit_auth_attempts, require_roles
from src.platform.account.models.request_models import (
    CreateApiKeyRequest,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    SignupRequest,
)
from src.platform.account.models.response_models import (
    ApiKeyListResponse,
    CreatedApiKeyResponse,
    MeResponse,
    TokenResponse,
)
from src.platform.account.repositories.api_key_repository import ApiKeyRepository
from src.platform.account.repositories.refresh_token_repository import RefreshTokenRepository
from src.platform.account.repositories.tenant_repository import TenantRepository
from src.platform.account.repositories.user_repository import UserRepository
from src.platform.account.services.account_service import AccountService
from src.platform.account.services.api_key_service import ApiKeyService
from src.platform.account.services.auth_service import AuthService

auth_router = APIRouter()
account_router = APIRouter()

KeyAdmin = Annotated[Principal, Depends(require_roles(Role.OWNER, Role.ADMIN))]


def get_auth_service(resources: ResourcesDep) -> AuthService:
    database = resources.mongo.database
    return AuthService(
        settings=resources.settings.auth,
        tokens=TokenService(resources.settings.auth),
        tenants=TenantRepository(database),
        users=UserRepository(database),
        refresh_tokens=RefreshTokenRepository(database),
    )


def get_account_service(resources: ResourcesDep) -> AccountService:
    from src.platform.billing.api.routes import build_billing_service

    database = resources.mongo.database
    return AccountService(
        tenants=TenantRepository(database),
        users=UserRepository(database),
        billing=build_billing_service(resources),
        plans=resources.settings.billing,
    )


def get_api_key_service(resources: ResourcesDep) -> ApiKeyService:
    return ApiKeyService(
        repository=ApiKeyRepository(resources.mongo.database),
        pepper=resources.settings.auth.api_key_pepper.get_secret_value(),
    )


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
_auth_limited = [Depends(limit_auth_attempts)]

# -- auth ---------------------------------------------------------------------


@auth_router.post("/signup", response_model=TokenResponse, status_code=201, dependencies=_auth_limited)
async def signup(body: SignupRequest, service: AuthServiceDep) -> TokenResponse:
    return await service.signup(body)


@auth_router.post("/login", response_model=TokenResponse, dependencies=_auth_limited)
async def login(body: LoginRequest, service: AuthServiceDep) -> TokenResponse:
    return await service.login(body)


@auth_router.post("/refresh", response_model=TokenResponse, dependencies=_auth_limited)
async def refresh(body: RefreshRequest, service: AuthServiceDep) -> TokenResponse:
    return await service.refresh(body.refresh_token)


@auth_router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(body: LogoutRequest, service: AuthServiceDep) -> Response:
    await service.logout(body.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# -- account ------------------------------------------------------------------


@account_router.get("/me", response_model=MeResponse)
async def me(principal: CurrentUser, service: Annotated[AccountService, Depends(get_account_service)]) -> MeResponse:
    return await service.me(principal)


@account_router.get("/api-keys", response_model=ApiKeyListResponse)
async def list_api_keys(
    principal: CurrentUser, service: Annotated[ApiKeyService, Depends(get_api_key_service)]
) -> ApiKeyListResponse:
    return ApiKeyListResponse(items=await service.list(principal))


@account_router.post("/api-keys", response_model=CreatedApiKeyResponse, status_code=201)
async def create_api_key(
    body: CreateApiKeyRequest,
    principal: KeyAdmin,
    service: Annotated[ApiKeyService, Depends(get_api_key_service)],
) -> CreatedApiKeyResponse:
    return await service.create(principal, body.name)


@account_router.delete("/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_api_key(
    key_id: str,
    principal: KeyAdmin,
    service: Annotated[ApiKeyService, Depends(get_api_key_service)],
) -> Response:
    await service.revoke(principal, key_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
