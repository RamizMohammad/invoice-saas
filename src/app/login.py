"""
Password hashing with Argon2id.

Hashing costs ~50 ms of CPU on purpose, so it runs in a worker thread and
never blocks the event loop.

Access and refresh tokens.

Access token: a short-lived HS256 JWT that names the user. The user, their
role and their account are read from the database on every request, so a
role change or removal takes effect at once.

Refresh token: an opaque random string. Only its SHA-256 hash is stored, so a
database leak does not leak usable tokens. Refresh tokens rotate on every use
(see AuthService.refresh).

Fixed-window rate limiting on Redis, used against password guessing.

One counter per (scope, subject, minute). If Redis is unreachable the limiter
fails open and logs a warning: an outage of the limiter must not lock
everyone out.

Signup, login, token refresh and logout.

Refresh tokens rotate: each use revokes the presented token and issues a new
one. Presenting a token that was already rotated means it was copied, so every
session of that user is revoked (refresh-token reuse detection).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from redis.asyncio import Redis

from src.app.account_settings import AuthSettings
from src.app.account_tables import AccountRepository, RefreshTokenRepository, UserRepository
from src.app.db import Document, DuplicateError, utcnow
from src.app.request_models import LoginRequest, SignupRequest
from src.app.response_models import TokenResponse
from src.app.roles import AccountStatus, Role
from src.common.context import RequestContext
from src.common.errors import BadRequestError, ConflictError, ForbiddenError, RateLimitedError, UnauthorizedError

# ---- passwords -----------------------------------------------------------------


_hasher = PasswordHasher()

# Verified against when the email does not exist, so a login for an unknown
# email takes as long as one for a known email with a wrong password.
_DUMMY_HASH = _hasher.hash("timing-equaliser-not-a-real-password")


async def hash_password(password: str) -> str:
    return await asyncio.to_thread(_hasher.hash, password)


async def verify_password(password_hash: str | None, password: str) -> bool:
    ok = await asyncio.to_thread(_verify, password_hash or _DUMMY_HASH, password)
    return ok and password_hash is not None


def needs_rehash(password_hash: str) -> bool:
    """True when the hash was made with older Argon2 parameters."""
    return _hasher.check_needs_rehash(password_hash)


def _verify(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


# ---- tokens --------------------------------------------------------------------


_ALGORITHM = "HS256"
_ACCESS_TYPE = "access"


@dataclass(frozen=True)
class IssuedAccessToken:
    token: str
    expires_in: int


class TokenService:
    def __init__(self, settings: AuthSettings) -> None:
        self._settings = settings
        self._secret = settings.jwt_secret.get_secret_value()

    def issue_access_token(self, user_id: str) -> IssuedAccessToken:
        now = datetime.now(UTC)
        ttl = self._settings.access_token_ttl_seconds
        payload = {
            "sub": user_id,
            "typ": _ACCESS_TYPE,
            "iss": self._settings.jwt_issuer,
            "iat": now,
            "exp": now + timedelta(seconds=ttl),
        }
        return IssuedAccessToken(token=jwt.encode(payload, self._secret, algorithm=_ALGORITHM), expires_in=ttl)

    def decode_access_token(self, token: str) -> str:
        """Return the user id the token was issued to."""
        try:
            payload = jwt.decode(
                token,
                self._secret,
                algorithms=[_ALGORITHM],
                issuer=self._settings.jwt_issuer,
                options={"require": ["sub", "typ", "exp", "iss"]},
            )
        except jwt.ExpiredSignatureError as exc:
            raise UnauthorizedError("Access token has expired.") from exc
        except jwt.PyJWTError as exc:
            raise UnauthorizedError("Access token is invalid.") from exc

        if payload.get("typ") != _ACCESS_TYPE:
            raise UnauthorizedError("Access token is invalid.")
        return payload["sub"]

    def new_refresh_token(self) -> tuple[str, str, datetime]:
        """Return (token for the client, hash to store, expiry)."""
        token = secrets.token_urlsafe(48)
        expires_at = datetime.now(UTC) + timedelta(seconds=self._settings.refresh_token_ttl_seconds)
        return token, hash_refresh_token(token), expires_at


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---- ratelimit -----------------------------------------------------------------


logger = logging.getLogger(__name__)

_WINDOW_SECONDS = 60


class RateLimiter:
    def __init__(self, redis: Redis, *, enabled: bool = True) -> None:
        self._redis = redis
        self._enabled = enabled

    async def enforce(self, scope: str, subject: str, limit: int) -> None:
        if not self._enabled:
            return
        now = int(time.time())
        key = f"accounts:rl:{scope}:{subject}:{now // _WINDOW_SECONDS}"
        try:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.incr(key)
                pipe.expire(key, _WINDOW_SECONDS + 5)
                count, _ = await pipe.execute()
        except Exception as exc:
            logger.warning("Rate limiter unavailable, allowing request | scope=%s | detail=%s", scope, exc)
            return
        if count > limit:
            logger.info("Rate limit exceeded | scope=%s | limit=%d/min", scope, limit)
            raise RateLimitedError(
                "Too many attempts. Try again in a minute.",
                headers={"Retry-After": str(_WINDOW_SECONDS - now % _WINDOW_SECONDS)},
            )


# ---- auth ----------------------------------------------------------------------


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
