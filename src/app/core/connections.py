"""
Process-wide resources, opened once and shared by the API and the worker.

`Resources` is the single place that owns connections. The API lifespan and
the worker startup both call `open()` / `close()`; routes reach the instance
through the `get_resources` dependency, and tests swap in fakes by building
`Resources` with their own members.

Connections the accounts app owns: its Postgres database, Redis (rate limits) and the extraction service client.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import cached_property

import httpx2
from fastapi import Request
from redis.asyncio import Redis

from src.app.accounts.billing import RazorpayClient
from src.app.accounts.settings import AccountsSettings
from src.app.core.db import Database
from src.app.core.queue import JobQueue
from src.app.core.storage import StorageBackend, build_storage
from src.app.documents.client import ExtractionClient
from src.common.config import Settings
from src.common.crypto import Cipher, EncryptedStorage

# ---- resources -----------------------------------------------------------------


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


# ---- resources -----------------------------------------------------------------


logger = logging.getLogger(__name__)


@dataclass
class AccountsResources:
    settings: AccountsSettings
    database: Database
    redis: Redis
    extraction: ExtractionClient
    razorpay: RazorpayClient

    @classmethod
    def from_settings(
        cls,
        settings: AccountsSettings,
        *,
        extraction_transport: httpx2.AsyncBaseTransport | None = None,
        razorpay_transport: httpx2.AsyncBaseTransport | None = None,
    ) -> AccountsResources:
        return cls(
            settings=settings,
            database=Database(settings.database),
            redis=Redis.from_url(settings.redis.url.get_secret_value()),
            extraction=ExtractionClient(settings.extraction, transport=extraction_transport),
            razorpay=RazorpayClient(settings.razorpay, transport=razorpay_transport),
        )

    async def open(self) -> None:
        await self.database.connect()
        logger.info("Accounts resources opened")

    async def redis_ping(self) -> None:
        await self.redis.ping()

    async def close(self) -> None:
        for name, closer in (
            ("extraction client", self.extraction.close),
            ("razorpay client", self.razorpay.close),
            ("redis", self.redis.aclose),
            ("database", self.database.close),
        ):
            try:
                await closer()
            except Exception:
                logger.exception("Failed to close %s", name)


def get_accounts_resources(request: Request) -> AccountsResources:
    return request.app.state.resources
