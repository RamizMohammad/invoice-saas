"""
Signup, login, token refresh and logout.

Refresh tokens rotate: each use revokes the presented token and issues a new
one. Presenting a token that was already rotated means it was copied, so every
session of that user is revoked (refresh-token reuse detection).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from pymongo.errors import DuplicateKeyError

from src.common.auth.passwords import hash_password, needs_rehash, verify_password
from src.common.auth.principal import Role
from src.common.auth.tokens import TokenService, hash_refresh_token
from src.common.config.settings import AuthSettings
from src.common.context.request_context import RequestContext
from src.common.db.repository import Document, utcnow
from src.common.errors.exceptions import BadRequestError, ConflictError, ForbiddenError, UnauthorizedError
from src.platform.account.models.request_models import LoginRequest, SignupRequest
from src.platform.account.models.response_models import TokenResponse
from src.platform.account.repositories.refresh_token_repository import RefreshTokenRepository
from src.platform.account.repositories.tenant_repository import TenantRepository, TenantStatus
from src.platform.account.repositories.user_repository import UserRepository

logger = logging.getLogger(__name__)

_BAD_CREDENTIALS = "Email or password is incorrect."
_BAD_REFRESH = "Refresh token is invalid or expired."


@dataclass(frozen=True)
class _Issued:
    response: TokenResponse
    refresh_token_id: str


class AuthService:
    def __init__(
        self,
        *,
        settings: AuthSettings,
        tokens: TokenService,
        tenants: TenantRepository,
        users: UserRepository,
        refresh_tokens: RefreshTokenRepository,
    ) -> None:
        self._settings = settings
        self._tokens = tokens
        self._tenants = tenants
        self._users = users
        self._refresh_tokens = refresh_tokens

    async def signup(self, request: SignupRequest) -> TokenResponse:
        RequestContext.set_function_type("AUTH-SIGNUP")
        if len(request.password) < self._settings.password_min_length:
            raise BadRequestError(f"Password must be at least {self._settings.password_min_length} characters.")
        if await self._users.email_exists(request.email):
            raise ConflictError("An account with this email already exists.")

        password_hash = await hash_password(request.password)
        tenant = await self._tenants.create(request.organization_name)
        try:
            user = await self._users.create(
                tenant["_id"],
                email=request.email,
                name=request.name,
                password_hash=password_hash,
                role=Role.OWNER,
            )
        except DuplicateKeyError as exc:
            # Lost a race with a concurrent signup for the same email.
            await self._tenants.delete(tenant["_id"])
            raise ConflictError("An account with this email already exists.") from exc

        RequestContext.set_tenant_id(tenant["_id"])
        logger.info("Tenant created | user=%s", user["_id"])
        return (await self._issue(user)).response

    async def login(self, request: LoginRequest) -> TokenResponse:
        RequestContext.set_function_type("AUTH-LOGIN")
        user = await self._users.find_by_email_for_login(request.email)
        password_ok = await verify_password(user["password_hash"] if user else None, request.password)
        if user is None or not password_ok:
            logger.info("Login rejected")
            raise UnauthorizedError(_BAD_CREDENTIALS)

        RequestContext.set_tenant_id(user["tenant_id"])
        await self._require_active_tenant(user["tenant_id"])

        fields: dict[str, object] = {"last_login_at": utcnow()}
        if needs_rehash(user["password_hash"]):
            fields["password_hash"] = await hash_password(request.password)
        await self._users.update(user["tenant_id"], user["_id"], fields)

        logger.info("Login succeeded | user=%s", user["_id"])
        return (await self._issue(user)).response

    async def refresh(self, refresh_token: str) -> TokenResponse:
        RequestContext.set_function_type("AUTH-REFRESH")
        record = await self._refresh_tokens.find_by_hash(hash_refresh_token(refresh_token))
        if record is None or record["expires_at"] <= utcnow():
            raise UnauthorizedError(_BAD_REFRESH)

        tenant_id = record["tenant_id"]
        RequestContext.set_tenant_id(tenant_id)

        if record["revoked_at"] is not None:
            revoked = await self._refresh_tokens.revoke_all_for_user(tenant_id, record["user_id"])
            logger.warning(
                "Refresh token reuse detected, sessions revoked | user=%s count=%d", record["user_id"], revoked
            )
            raise UnauthorizedError(_BAD_REFRESH)

        user = await self._users.get(tenant_id, record["user_id"])
        if user is None:
            raise UnauthorizedError(_BAD_REFRESH)
        await self._require_active_tenant(tenant_id)

        issued = await self._issue(user)
        if await self._refresh_tokens.revoke(tenant_id, record["_id"], replaced_by=issued.refresh_token_id) is None:
            # A concurrent refresh rotated it first: treat as reuse.
            await self._refresh_tokens.revoke_all_for_user(tenant_id, record["user_id"])
            raise UnauthorizedError(_BAD_REFRESH)
        return issued.response

    async def logout(self, refresh_token: str) -> None:
        RequestContext.set_function_type("AUTH-LOGOUT")
        record = await self._refresh_tokens.find_by_hash(hash_refresh_token(refresh_token))
        if record is not None and record["revoked_at"] is None:
            await self._refresh_tokens.revoke(record["tenant_id"], record["_id"])

    async def _require_active_tenant(self, tenant_id: str) -> None:
        tenant = await self._tenants.get(tenant_id)
        if tenant is None or tenant["status"] != TenantStatus.ACTIVE:
            raise ForbiddenError("This account is not active.")

    async def _issue(self, user: Document) -> _Issued:
        access = self._tokens.issue_access_token(user_id=user["_id"], tenant_id=user["tenant_id"], role=user["role"])
        token, token_hash, expires_at = self._tokens.new_refresh_token()
        record = await self._refresh_tokens.create(
            user["tenant_id"], user_id=user["_id"], token_hash=token_hash, expires_at=expires_at
        )
        response = TokenResponse(access_token=access.token, refresh_token=token, expires_in=access.expires_in)
        return _Issued(response=response, refresh_token_id=record["_id"])
