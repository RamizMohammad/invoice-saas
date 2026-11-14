"""
MongoDB connection manager.

Uses PyMongo's native async client (`AsyncMongoClient`), the official
successor to Motor; the call surface the base code uses (find, insert_one,
update_one, aggregate) is the same.

One client per process, created in the app or worker lifespan and closed on
shutdown. Repositories receive the database handle; they never build clients.
"""

from __future__ import annotations

import logging

from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from src.common.config.settings import MongoSettings

logger = logging.getLogger(__name__)


class MongoManager:
    def __init__(self, settings: MongoSettings) -> None:
        self._settings = settings
        self._client: AsyncMongoClient | None = None

    async def connect(self) -> None:
        if self._client is not None:
            return
        self._client = AsyncMongoClient(
            self._settings.uri.get_secret_value(),
            serverSelectionTimeoutMS=self._settings.server_selection_timeout_ms,
            connectTimeoutMS=self._settings.connect_timeout_ms,
            maxPoolSize=self._settings.max_pool_size,
            tz_aware=True,
        )
        logger.info("Mongo client created | database=%s", self._settings.database)

    @property
    def database(self) -> AsyncDatabase:
        if self._client is None:
            raise RuntimeError("MongoManager.connect() has not been called")
        return self._client[self._settings.database]

    async def ping(self) -> None:
        await self.database.command("ping")

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None
            logger.info("Mongo client closed")
