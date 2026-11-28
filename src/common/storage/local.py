"""Filesystem storage backend, for development and tests."""

from __future__ import annotations

import asyncio
import os
import shutil
from pathlib import Path

from src.common.storage.base import ObjectNotFoundError, StorageBackend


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
