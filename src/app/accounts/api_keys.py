"""
API key format, generation and hashing.

A key looks like `ep_<prefix>_<secret>`:
    prefix  12 lowercase chars, stored in clear, shown in listings, used for lookup
    secret  40 random chars, never stored

Only HMAC-SHA256(pepper, full key) is stored. The pepper lives in settings,
not the database, so a database dump alone cannot be used to verify guesses.

API keys for the customer API. Owners and admins create and revoke them.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
import string
from dataclasses import dataclass

from src.app.accounts.members import Caller, require_role
from src.app.accounts.models import ApiKeyInfo, CreatedApiKeyResponse
from src.app.accounts.roles import Role
from src.app.accounts.tables import ApiKeyRepository
from src.app.core.db import Document
from src.common.errors import ConflictError, NotFoundError

# ---- api keys ------------------------------------------------------------------


KEY_PREFIX = "ep"
_PREFIX_ALPHABET = string.ascii_lowercase + string.digits
_PREFIX_LENGTH = 12
_KEY_PATTERN = re.compile(rf"^{KEY_PREFIX}_([a-z0-9]{{{_PREFIX_LENGTH}}})_([A-Za-z0-9_\-]{{40,}})$")


@dataclass(frozen=True)
class GeneratedApiKey:
    key: str  # shown to the user exactly once
    prefix: str


def generate_api_key() -> GeneratedApiKey:
    prefix = "".join(secrets.choice(_PREFIX_ALPHABET) for _ in range(_PREFIX_LENGTH))
    secret = secrets.token_urlsafe(30)  # 40 characters
    return GeneratedApiKey(key=f"{KEY_PREFIX}_{prefix}_{secret}", prefix=prefix)


def parse_prefix(key: str) -> str | None:
    """Return the lookup prefix, or None when the string is not a well-formed key."""
    match = _KEY_PATTERN.match(key)
    return match.group(1) if match else None


def hash_api_key(key: str, pepper: str) -> str:
    return hmac.new(pepper.encode(), key.encode(), hashlib.sha256).hexdigest()


def verify_api_key(key: str, stored_hash: str, pepper: str) -> bool:
    return hmac.compare_digest(hash_api_key(key, pepper), stored_hash)


# ---- api key -------------------------------------------------------------------


logger = logging.getLogger(__name__)

MAX_ACTIVE_KEYS = 25


class ApiKeyService:
    def __init__(self, *, repository: ApiKeyRepository, pepper: str) -> None:
        self._keys = repository
        self._pepper = pepper

    async def create(self, caller: Caller, name: str) -> CreatedApiKeyResponse:
        require_role(caller, Role.OWNER, Role.ADMIN)
        if await self._keys.count_active(caller.account_id) >= MAX_ACTIVE_KEYS:
            raise ConflictError(f"An account can have at most {MAX_ACTIVE_KEYS} active API keys.")
        generated = generate_api_key()
        record = await self._keys.create(
            caller.account_id,
            name=name,
            prefix=generated.prefix,
            key_hash=hash_api_key(generated.key, self._pepper),
            created_by=caller.user_id or "",
        )
        logger.info("API key created | account=%s key=%s", caller.account_id, record["id"])
        return CreatedApiKeyResponse(**_info(record).model_dump(), key=generated.key)

    async def list(self, caller: Caller) -> list[ApiKeyInfo]:
        require_role(caller, Role.OWNER, Role.ADMIN)
        return [_info(record) for record in await self._keys.list_active(caller.account_id)]

    async def revoke(self, caller: Caller, key_id: str) -> None:
        require_role(caller, Role.OWNER, Role.ADMIN)
        if await self._keys.revoke(caller.account_id, key_id) is None:
            # Same answer for another account's key and no such key.
            raise NotFoundError("API key not found.")
        logger.info("API key revoked | account=%s key=%s", caller.account_id, key_id)


def _info(record: Document) -> ApiKeyInfo:
    return ApiKeyInfo(
        id=record["id"],
        name=record["name"],
        prefix=f"{KEY_PREFIX}_{record['prefix']}",
        created_at=record["created_at"],
        last_used_at=record["last_used_at"],
    )
