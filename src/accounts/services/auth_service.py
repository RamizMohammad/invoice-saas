"""
Signup, login, token refresh and logout.

Refresh tokens rotate: each use revokes the presented token and issues a new
one. Presenting a token that was already rotated means it was copied, so every
session of that user is revoked (refresh-token reuse detection).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from src.accounts.models.requests import LoginRequest, SignupRequest
from src.accounts.models.responses import TokenResponse
from src.accounts.models.roles import AccountStatus, Role
from src.accounts.repositories.account_repository import AccountRepository
from src.accounts.repositories.refresh_token_repository import RefreshTokenRepository
from src.accounts.repositories.user_repository import UserRepository
from src.accounts.security.passwords import hash_password, needs_rehash, verify_password
from src.accounts.security.tokens import TokenService, hash_refresh_token
from src.accounts.settings import AuthSettings
from src.common.context.request_context import RequestContext
from src.common.db.repository import Document, DuplicateError, utcnow
from src.common.errors.exceptions import BadRequestError, ConflictError, ForbiddenError, UnauthorizedError

logger = logging.getLogger(__name__)

_BAD_CREDENTIALS = "Email or password is incorrect."
_BAD_REFRESH = "Refresh token is invalid or expired."
EMAIL_TAKEN = "An account with this email already exists."


def check_password_length(password: str, settings: AuthSettings) -> None:
    if len(password) < settings.password_min_length:
        raise BadRequestError(f"Password must be at least {settings.password_min_length} characters.")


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
        accounts: AccountRepository,
        users: UserRepository,
        refresh_tokens: RefreshTokenRepository,
        default_plan: str = "free",
    ) -> None:
        self._settings = settings
        self._default_plan = default_plan
        self._tokens = tokens
        self._accounts = accounts
        self._users = users
        self._refresh_tokens = refresh_tokens

    async def signup(self, request: SignupRequest) -> TokenResponse:
        """Create an account and its owner."""
        RequestContext.set_function_type("AUTH-SIGNUP")
        check_password_length(request.password, self._settings)
        if await self._users.email_exists(request.email):
            raise ConflictError(EMAIL_TAKEN)

        password_hash = await hash_password(request.password)
        account = await self._accounts.create(request.organization_name, plan=self._default_plan)
        try:
            user = await self._users.create(
                account["id"], email=request.email, name=request.name, password_hash=password_hash, role=Role.OWNER
            )
        except DuplicateError as exc:
            # Lost a race with a concurrent signup for the same email.
            await self._accounts.delete(account["id"])
            raise ConflictError(EMAIL_TAKEN) from exc

        logger.info("Account created | account=%s user=%s", account["id"], user["id"])
        return (await self._issue(user)).response

    async def login(self, request: LoginRequest) -> TokenResponse:
        RequestContext.set_function_type("AUTH-LOGIN")
        user = await self._users.find_by_email(request.email)
        password_ok = await verify_password(user["password_hash"] if user else None, request.password)
        if user is None or not password_ok:
            logger.info("Login rejected")
            raise UnauthorizedError(_BAD_CREDENTIALS)
        await self._require_active_account(user["account_id"])

        fields: dict[str, object] = {"last_login_at": utcnow()}
        if needs_rehash(user["password_hash"]):
            fields["password_hash"] = await hash_password(request.password)
        await self._users.update(user["id"], fields)

        logger.info("Login succeeded | user=%s", user["id"])
        return (await self._issue(user)).response

    async def refresh(self, refresh_token: str) -> TokenResponse:
        RequestContext.set_function_type("AUTH-REFRESH")
        record = await self._refresh_tokens.find_by_hash(hash_refresh_token(refresh_token))
        if record is None or record["expires_at"] <= utcnow():
            raise UnauthorizedError(_BAD_REFRESH)

        if record["revoked_at"] is not None:
            revoked = await self._refresh_tokens.revoke_all_for_user(record["user_id"])
            logger.warning(
                "Refresh token reuse detected, sessions revoked | user=%s count=%d", record["user_id"], revoked
            )
            raise UnauthorizedError(_BAD_REFRESH)

        user = await self._users.get(record["user_id"])
        if user is None:
            raise UnauthorizedError(_BAD_REFRESH)
        await self._require_active_account(user["account_id"])

        issued = await self._issue(user)
        if await self._refresh_tokens.revoke(record["id"], replaced_by=issued.refresh_token_id) is None:
            # A concurrent refresh rotated it first: treat as reuse.
            await self._refresh_tokens.revoke_all_for_user(record["user_id"])
            raise UnauthorizedError(_BAD_REFRESH)
        return issued.response

    async def logout(self, refresh_token: str) -> None:
        RequestContext.set_function_type("AUTH-LOGOUT")
        record = await self._refresh_tokens.find_by_hash(hash_refresh_token(refresh_token))
        if record is not None and record["revoked_at"] is None:
            await self._refresh_tokens.revoke(record["id"])

    async def _require_active_account(self, account_id: str) -> None:
        account = await self._accounts.get(account_id)
        if account is None or account["status"] != AccountStatus.ACTIVE:
            raise ForbiddenError("This account is not active.")

    async def _issue(self, user: Document) -> _Issued:
        access = self._tokens.issue_access_token(user["id"])
        token, token_hash, expires_at = self._tokens.new_refresh_token()
        record = await self._refresh_tokens.create(user_id=user["id"], token_hash=token_hash, expires_at=expires_at)
        response = TokenResponse(access_token=access.token, refresh_token=token, expires_in=access.expires_in)
        return _Issued(response=response, refresh_token_id=record["id"])
