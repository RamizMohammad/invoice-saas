"""
Process-wide resources, opened once and shared by the API and the worker.

`Resources` is the single place that owns connections. The API lifespan and
the worker startup both call `open()` / `close()`; routes reach the instance
through the `get_resources` dependency, and tests swap in fakes by building
`Resources` with their own members.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import cached_property

from fastapi import Request

from src.common.config.settings import Settings
from src.common.db.database import Database
from src.common.queue.redis_queue import JobQueue
from src.common.security.crypto import Cipher, EncryptedStorage
from src.common.storage.base import StorageBackend
from src.common.storage.factory import build_storage

logger = logging.getLogger(__name__)


@dataclass
class Resources:
    settings: Settings
    database: Database
    queue: JobQueue
    storage: StorageBackend

    @classmethod
    def from_settings(cls, settings: Settings) -> Resources:
        cipher = build_cipher(settings)
        database = Database(settings.database)
        storage = build_storage(settings.storage, database)
        if cipher.enabled:
            storage = EncryptedStorage(storage, cipher)
        return cls(settings=settings, database=database, queue=JobQueue(settings.redis), storage=storage)

    @cached_property
    def cipher(self) -> Cipher:
        return build_cipher(self.settings)

    async def open(self) -> None:
        await self.database.connect()
        await self.queue.connect()
        logger.info("Resources opened | storage=%s", type(self.storage).__name__)

    async def close(self) -> None:
        # Close in reverse order of opening; one failure must not skip the rest.
        for name, closer in (
            ("storage", self.storage.close),
            ("queue", self.queue.close),
            ("database", self.database.close),
        ):
            try:
                await closer()
            except Exception:
                logger.exception("Failed to close %s", name)


def build_cipher(settings: Settings) -> Cipher:
    security = settings.security
    keys = {kid: key.get_secret_value() for kid, key in security.encryption_keys.items()}
    return Cipher(keys, security.active_key_id)


def get_resources(request: Request) -> Resources:
    return request.app.state.resources
