"""
Access and refresh tokens.

Access token: a short-lived HS256 JWT that names the user. The user, their
role and their account are read from the database on every request, so a
role change or removal takes effect at once.

Refresh token: an opaque random string. Only its SHA-256 hash is stored, so a
database leak does not leak usable tokens. Refresh tokens rotate on every use
(see AuthService.refresh).
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

from src.accounts.settings import AuthSettings
from src.common.errors.exceptions import UnauthorizedError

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
