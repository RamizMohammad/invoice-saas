"""API keys for the customer API. Owners and admins create and revoke them."""

from __future__ import annotations

import logging

from src.accounts.models.responses import ApiKeyInfo, CreatedApiKeyResponse
from src.accounts.models.roles import Role
from src.accounts.repositories.api_key_repository import ApiKeyRepository
from src.accounts.security.api_keys import KEY_PREFIX, generate_api_key, hash_api_key
from src.accounts.services.member_service import Caller, require_role
from src.common.db.repository import Document
from src.common.errors.exceptions import ConflictError, NotFoundError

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
