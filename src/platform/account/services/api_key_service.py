from __future__ import annotations

import logging

from src.common.auth.api_keys import generate_api_key, hash_api_key
from src.common.auth.principal import Principal
from src.common.context.request_context import RequestContext
from src.common.db.repository import Document
from src.common.errors.exceptions import ConflictError, NotFoundError
from src.platform.account.models.response_models import ApiKeyInfo, CreatedApiKeyResponse
from src.platform.account.repositories.api_key_repository import ApiKeyRepository

logger = logging.getLogger(__name__)

MAX_ACTIVE_KEYS_PER_TENANT = 25


class ApiKeyService:
    def __init__(self, *, repository: ApiKeyRepository, pepper: str) -> None:
        self._keys = repository
        self._pepper = pepper

    async def create(self, principal: Principal, name: str) -> CreatedApiKeyResponse:
        RequestContext.set_function_type("API-KEY-CREATE")
        if await self._keys.count_active(principal.tenant_id) >= MAX_ACTIVE_KEYS_PER_TENANT:
            raise ConflictError(f"A tenant can have at most {MAX_ACTIVE_KEYS_PER_TENANT} active API keys.")

        generated = generate_api_key()
        record = await self._keys.create(
            principal.tenant_id,
            name=name,
            prefix=generated.prefix,
            key_hash=hash_api_key(generated.key, self._pepper),
            created_by=principal.user_id or "",
        )
        logger.info("API key created | key_id=%s prefix=%s", record["_id"], generated.prefix)
        return CreatedApiKeyResponse(**_info(record).model_dump(), key=generated.key)

    async def list(self, principal: Principal) -> list[ApiKeyInfo]:
        return [_info(record) for record in await self._keys.list_active(principal.tenant_id)]

    async def revoke(self, principal: Principal, key_id: str) -> None:
        RequestContext.set_function_type("API-KEY-REVOKE")
        if await self._keys.revoke(principal.tenant_id, key_id) is None:
            # Same answer for "another tenant's key" and "no such key": no probing.
            raise NotFoundError("API key not found.")
        logger.info("API key revoked | key_id=%s", key_id)


def _info(record: Document) -> ApiKeyInfo:
    return ApiKeyInfo(
        id=record["_id"],
        name=record["name"],
        prefix=f"ep_{record['prefix']}",
        created_at=record["created_at"],
        last_used_at=record["last_used_at"],
    )
