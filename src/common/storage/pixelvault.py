"""
PixelVault storage backend (github.com/RamizMohammad/PixelVault).

PixelVault stores files byte-for-byte and names them itself:

    POST   /files?user_id=…   multipart "file"  -> {"ok": true, "file_id": "<uuid>", "meta_id": …}
    GET    /files/{file_id}                     -> the bytes (404 when missing)
    DELETE /files/{file_id}                     -> {"ok": true, …} (404 when missing)
    GET    /health

This service addresses objects by key (`documents/<id>/original.pdf`), so the
key -> file_id mapping lives in the `storage_objects` table of the extraction
database. Every file is uploaded under one PixelVault user
(STORAGE__PIXELVAULT_USER_ID), which keeps them together in its admin panel.

PixelVault's file API has no authentication: anyone who can reach it and knows
a file_id can read or delete that file. Keep it on a private network, and set
SECURITY__ENCRYPTION_KEYS so it only ever holds ciphertext. Staging and
production refuse to start without a key (settings validation).
"""

from __future__ import annotations

import logging

import httpx2
from sqlalchemy import BigInteger, Column, DateTime, String, Table, delete, select
from sqlalchemy.dialects.postgresql import insert

from src.common.config.settings import StorageSettings
from src.common.db.database import Database
from src.common.db.metadata import metadata
from src.common.db.repository import utcnow
from src.common.storage.base import ObjectNotFoundError, StorageBackend

logger = logging.getLogger(__name__)

storage_objects = Table(
    "storage_objects",
    metadata,
    Column("key", String(512), primary_key=True),
    Column("file_id", String(64), nullable=False),
    Column("size_bytes", BigInteger, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
_c = storage_objects.c


class PixelVaultError(RuntimeError):
    """PixelVault answered with something other than success or not-found."""


def _like_prefix(prefix: str) -> str:
    return prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


class PixelVaultStorage(StorageBackend):
    def __init__(
        self,
        settings: StorageSettings,
        database: Database,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        if not settings.pixelvault_url:
            raise ValueError("STORAGE__PIXELVAULT_URL is required for the pixelvault backend")
        self._database = database
        self._user_id = settings.pixelvault_user_id
        self._client = httpx2.AsyncClient(
            base_url=settings.pixelvault_url.rstrip("/"),
            timeout=settings.pixelvault_timeout_seconds,
            transport=transport,
        )

    # -- mapping ---------------------------------------------------------------

    async def _file_id(self, key: str) -> str | None:
        async with self._database.engine.connect() as conn:
            return (await conn.execute(select(_c.file_id).where(_c.key == key))).scalar_one_or_none()

    # -- PixelVault calls --------------------------------------------------------

    async def _upload(self, key: str, data: bytes, content_type: str | None) -> str:
        filename = key.rsplit("/", 1)[-1]
        response = await self._client.post(
            "/files",
            params={"user_id": self._user_id},
            files={"file": (filename, data, content_type or "application/octet-stream")},
        )
        if response.status_code != 200:
            raise PixelVaultError(f"upload failed: status={response.status_code} body={response.text[:300]}")
        try:
            file_id = str(response.json()["file_id"])
        except (ValueError, KeyError, TypeError) as exc:
            raise PixelVaultError(f"upload returned no file_id: {response.text[:300]}") from exc
        return file_id

    async def _remove(self, file_id: str) -> None:
        response = await self._client.delete(f"/files/{file_id}")
        if response.status_code not in (200, 404):
            raise PixelVaultError(f"delete failed: status={response.status_code} body={response.text[:300]}")

    # -- StorageBackend ------------------------------------------------------------

    async def put(self, key: str, data: bytes, content_type: str | None = None) -> None:
        file_id = await self._upload(key, data, content_type)
        try:
            async with self._database.engine.begin() as conn:
                previous = (
                    await conn.execute(select(_c.file_id).where(_c.key == key).with_for_update())
                ).scalar_one_or_none()
                statement = insert(storage_objects).values(
                    key=key, file_id=file_id, size_bytes=len(data), created_at=utcnow()
                )
                await conn.execute(
                    statement.on_conflict_do_update(
                        index_elements=[_c.key],
                        set_={"file_id": file_id, "size_bytes": len(data), "created_at": utcnow()},
                    )
                )
        except Exception:
            await self._remove_quietly(file_id)  # don't leave an orphan behind
            raise
        if previous and previous != file_id:  # the key was overwritten
            await self._remove_quietly(previous)

    async def get(self, key: str) -> bytes:
        file_id = await self._file_id(key)
        if file_id is None:
            raise ObjectNotFoundError(key)
        response = await self._client.get(f"/files/{file_id}", params={"download": "true"})
        if response.status_code == 404:
            raise ObjectNotFoundError(key)
        if response.status_code != 200:
            raise PixelVaultError(f"download failed: status={response.status_code} body={response.text[:300]}")
        return response.content

    async def delete(self, key: str) -> None:
        file_id = await self._file_id(key)
        if file_id is None:
            return
        await self._remove(file_id)  # raises before the mapping goes, so a failed delete can be retried
        async with self._database.engine.begin() as conn:
            await conn.execute(delete(storage_objects).where(_c.key == key))

    async def delete_prefix(self, prefix: str) -> int:
        if not prefix.endswith("/") or prefix.count("/") < 2:  # at least documents/<id>/
            raise ValueError(f"Refusing to delete a broad prefix: {prefix!r}")
        async with self._database.engine.connect() as conn:
            keys = (await conn.execute(select(_c.key).where(_c.key.like(_like_prefix(prefix), escape="\\")))).scalars()
            keys = list(keys)
        for key in keys:
            await self.delete(key)
        return len(keys)

    async def exists(self, key: str) -> bool:
        return await self._file_id(key) is not None

    async def ping(self) -> None:
        response = await self._client.get("/health")
        if response.status_code != 200:
            raise PixelVaultError(f"health check failed: status={response.status_code}")

    async def close(self) -> None:
        await self._client.aclose()

    async def _remove_quietly(self, file_id: str) -> None:
        try:
            await self._remove(file_id)
        except Exception:
            logger.warning("Could not delete PixelVault file %s; it is left orphaned", file_id, exc_info=True)
