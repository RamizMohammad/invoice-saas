"""
Object storage interface.

Documents and page images are stored under keys built by `object_key()`,
e.g. `documents/<document_id>/original.pdf`. Every segment is validated, so a
crafted id cannot point outside its own folder.

Filesystem storage backend, for development and tests.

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

import asyncio
import logging
import os
import re
import shutil
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import httpx2
from sqlalchemy import BigInteger, Column, DateTime, String, Table, delete, select
from sqlalchemy.dialects.postgresql import insert

from src.app.core.db import Database, metadata, utcnow
from src.common.config import StorageBackendKind, StorageSettings
from src.common.errors import ServiceUnavailableError

# ---- base ----------------------------------------------------------------------


_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9._\-]+$")


class ObjectNotFoundError(LookupError):
    """Raised when a key does not exist in storage."""


def object_key(*parts: str) -> str:
    """Build a storage key from validated segments: `documents/<id>/original.pdf`."""
    if len(parts) < 2:
        raise ValueError("object_key needs at least two segments")
    for segment in parts:
        if not segment or segment in {".", ".."} or not _SAFE_SEGMENT.match(segment):
            raise ValueError(f"Unsafe storage key segment: {segment!r}")
    return "/".join(parts)


class StorageBackend(ABC):
    @abstractmethod
    async def put(self, key: str, data: bytes, content_type: str | None = None) -> None: ...

    @abstractmethod
    async def get(self, key: str) -> bytes:
        """Return the object's bytes, or raise ObjectNotFoundError."""

    @abstractmethod
    async def delete(self, key: str) -> None:
        """Delete the object. Deleting a missing key is not an error."""

    @abstractmethod
    async def delete_prefix(self, prefix: str) -> int:
        """Delete every object under `prefix` (must end with '/'). Returns how many."""

    @abstractmethod
    async def exists(self, key: str) -> bool: ...

    @abstractmethod
    async def ping(self) -> None:
        """Raise if the backend is unreachable."""

    async def close(self) -> None:  # noqa: B027 - optional hook
        """Release resources. Optional."""


# ---- local ---------------------------------------------------------------------


class LocalStorage(StorageBackend):
    def __init__(self, root: str | Path) -> None:
        self._root = Path(root).resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self._root / key).resolve()
        # Defence in depth on top of object_key(): never leave the root.
        if self._root not in path.parents:
            raise ValueError(f"Key escapes storage root: {key!r}")
        return path

    async def put(self, key: str, data: bytes, content_type: str | None = None) -> None:
        path = self._path(key)
        await asyncio.to_thread(_atomic_write, path, data)

    async def get(self, key: str) -> bytes:
        path = self._path(key)
        try:
            return await asyncio.to_thread(path.read_bytes)
        except FileNotFoundError as exc:
            raise ObjectNotFoundError(key) from exc

    async def delete(self, key: str) -> None:
        path = self._path(key)
        await asyncio.to_thread(path.unlink, missing_ok=True)

    async def delete_prefix(self, prefix: str) -> int:
        _require_folder_prefix(prefix)
        folder = self._path(prefix.rstrip("/"))
        return await asyncio.to_thread(_remove_tree, folder)

    async def exists(self, key: str) -> bool:
        return await asyncio.to_thread(self._path(key).is_file)

    async def ping(self) -> None:
        if not await asyncio.to_thread(os.access, self._root, os.W_OK):
            raise PermissionError(f"Storage root is not writable: {self._root}")


def _require_folder_prefix(prefix: str) -> None:
    if not prefix.endswith("/") or prefix.count("/") < 2:  # at least documents/<id>/
        raise ValueError(f"Refusing to delete a broad prefix: {prefix!r}")


def _remove_tree(folder: Path) -> int:
    if not folder.is_dir():
        return 0
    files = [p for p in folder.rglob("*") if p.is_file()]
    shutil.rmtree(folder)
    return len(files)


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


# ---- pixelvault ----------------------------------------------------------------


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


class PixelVaultError(ServiceUnavailableError):
    """
    PixelVault was unreachable, timed out, or answered with something other than
    success or not-found. Answered as 503 storage_unavailable; the cause and the
    configured URL go to the log, not to the caller.
    """

    code = "storage_unavailable"
    message = "File storage is unavailable. Try again shortly."

    def __init__(self, detail: str) -> None:
        super().__init__()
        self.detail = detail
        logger.error("PixelVault error | %s | check STORAGE__PIXELVAULT_URL and the pixelvault service", detail)

    def __str__(self) -> str:
        return self.detail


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
        self._url = settings.pixelvault_url.rstrip("/")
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

    async def _call(self, method: str, path: str, **kwargs: Any) -> httpx2.Response:
        try:
            return await self._client.request(method, path, **kwargs)
        except httpx2.HTTPError as exc:
            raise PixelVaultError(f"{method} {self._url}{path}: {type(exc).__name__}: {exc or 'no detail'}") from exc

    async def _upload(self, key: str, data: bytes, content_type: str | None) -> str:
        filename = key.rsplit("/", 1)[-1]
        response = await self._call(
            "POST",
            "/files",
            params={"user_id": self._user_id},
            files={"file": (filename, data, content_type or "application/octet-stream")},
        )
        if response.status_code == 413:
            raise PixelVaultError(
                f"upload of {len(data)} bytes refused as too large (413) by {self._url}. A proxy in front of "
                "PixelVault (nginx allows 1 MB by default) needs a higher limit, e.g. client_max_body_size 32m; "
                "uploads can be up to UPLOAD__MAX_FILE_SIZE_MB (30 by default)"
            )
        if response.status_code != 200:
            raise PixelVaultError(f"upload failed: status={response.status_code} body={response.text[:300]}")
        try:
            file_id = str(response.json()["file_id"])
        except (ValueError, KeyError, TypeError) as exc:
            raise PixelVaultError(f"upload returned no file_id: {response.text[:300]}") from exc
        return file_id

    async def _remove(self, file_id: str) -> None:
        response = await self._call("DELETE", f"/files/{file_id}")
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
        response = await self._call("GET", f"/files/{file_id}", params={"download": "true"})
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
        response = await self._call("GET", "/health")
        if response.status_code != 200:
            raise PixelVaultError(f"health check failed: status={response.status_code}")

    async def close(self) -> None:
        await self._client.aclose()

    async def _remove_quietly(self, file_id: str) -> None:
        try:
            await self._remove(file_id)
        except Exception:
            logger.warning("Could not delete PixelVault file %s; it is left orphaned", file_id, exc_info=True)


# ---- factory -------------------------------------------------------------------


def build_storage(settings: StorageSettings, database: Database | None = None) -> StorageBackend:
    if settings.backend is StorageBackendKind.PIXELVAULT:
        from src.app.core.storage import PixelVaultStorage

        if database is None:
            raise ValueError("The pixelvault backend keeps its key map in the database; pass the Database")
        return PixelVaultStorage(settings, database)

    from src.app.core.storage import LocalStorage

    return LocalStorage(settings.local_root)
