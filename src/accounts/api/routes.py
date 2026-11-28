"""
Accounts routes:

    POST   /api/auth/signup          create an account and its owner, return tokens
    POST   /api/auth/login
    POST   /api/auth/refresh         rotate the refresh token
    POST   /api/auth/logout          revoke a refresh token
    GET    /api/me                   the signed-in user and their account
    GET    /api/members              everyone in the account
    POST   /api/members              owner and admins
    PATCH  /api/members/{user_id}    owner only: change a role
    DELETE /api/members/{user_id}    owner and admins
    GET    /api/api-keys             owner and admins
    POST   /api/api-keys             owner and admins; the key is shown once
    DELETE /api/api-keys/{key_id}    owner and admins
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status

from src.accounts.api.deps import (
    ApiKeyServiceDep,
    AuthServiceDep,
    CurrentCaller,
    MemberServiceDep,
    limit_auth_attempts,
)
from src.accounts.models.requests import (
    AddMemberRequest,
    ChangeRoleRequest,
    CreateApiKeyRequest,
    LoginRequest,
    RefreshRequest,
    SignupRequest,
)
from src.accounts.models.responses import (
    ApiKeyListResponse,
    CreatedApiKeyResponse,
    MemberListResponse,
    MeResponse,
    TokenResponse,
    UserInfo,
)

auth_router = APIRouter()
account_router = APIRouter()

_limited = [Depends(limit_auth_attempts)]


@auth_router.post("/signup", response_model=TokenResponse, status_code=201, dependencies=_limited)
async def signup(body: SignupRequest, service: AuthServiceDep) -> TokenResponse:
    return await service.signup(body)


@auth_router.post("/login", response_model=TokenResponse, dependencies=_limited)
async def login(body: LoginRequest, service: AuthServiceDep) -> TokenResponse:
    return await service.login(body)


@auth_router.post("/refresh", response_model=TokenResponse, dependencies=_limited)
async def refresh(body: RefreshRequest, service: AuthServiceDep) -> TokenResponse:
    return await service.refresh(body.refresh_token)


@auth_router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(body: RefreshRequest, service: AuthServiceDep) -> Response:
    await service.logout(body.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@account_router.get("/me", response_model=MeResponse)
async def me(caller: CurrentCaller, service: MemberServiceDep) -> MeResponse:
    return service.me(caller)


@account_router.get("/members", response_model=MemberListResponse)
async def list_members(caller: CurrentCaller, service: MemberServiceDep) -> MemberListResponse:
    return MemberListResponse(items=await service.list(caller))


@account_router.post("/members", response_model=UserInfo, status_code=201)
async def add_member(body: AddMemberRequest, caller: CurrentCaller, service: MemberServiceDep) -> UserInfo:
    return await service.add(caller, body)


@account_router.patch("/members/{user_id}", response_model=UserInfo)
async def change_role(
    user_id: str, body: ChangeRoleRequest, caller: CurrentCaller, service: MemberServiceDep
) -> UserInfo:
    return await service.change_role(caller, user_id, body)


@account_router.delete("/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(user_id: str, caller: CurrentCaller, service: MemberServiceDep) -> Response:
    await service.remove(caller, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@account_router.get("/api-keys", response_model=ApiKeyListResponse)
async def list_api_keys(caller: CurrentCaller, service: ApiKeyServiceDep) -> ApiKeyListResponse:
    return ApiKeyListResponse(items=await service.list(caller))


@account_router.post("/api-keys", response_model=CreatedApiKeyResponse, status_code=201)
async def create_api_key(
    body: CreateApiKeyRequest, caller: CurrentCaller, service: ApiKeyServiceDep
) -> CreatedApiKeyResponse:
    return await service.create(caller, body.name)


@account_router.delete("/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_api_key(key_id: str, caller: CurrentCaller, service: ApiKeyServiceDep) -> Response:
    await service.revoke(caller, key_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
