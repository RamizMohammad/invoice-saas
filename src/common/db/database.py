"""
PostgreSQL connection manager (SQLAlchemy async engine on asyncpg).

One engine per process, created in the app or worker lifespan and disposed on
shutdown. Repositories receive the Database; they never build engines.
Tables are created by migrations (`alembic -n extraction upgrade head`), not
at startup.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from src.common.config.settings import DatabaseSettings

logger = logging.getLogger(__name__)


def _json_default(value: Any) -> Any:
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    raise TypeError(f"{type(value).__name__} is not JSON serialisable")


def json_dumps(value: Any) -> str:
    return json.dumps(value, default=_json_default)


def build_engine(settings: DatabaseSettings, *, database: str | None = None, **kwargs: Any) -> AsyncEngine:
    return create_async_engine(
        settings.url(database=database),
        pool_size=settings.pool_size,
        max_overflow=settings.max_overflow,
        pool_timeout=settings.pool_timeout_seconds,
        pool_pre_ping=True,
        connect_args={"timeout": settings.connect_timeout_seconds},
        json_serializer=json_dumps,
        **kwargs,
    )


class Database:
    def __init__(self, settings: DatabaseSettings) -> None:
        self._settings = settings
        self._engine: AsyncEngine | None = None

    async def connect(self) -> None:
        if self._engine is None:
            self._engine = build_engine(self._settings)
            logger.info("Database engine created | host=%s database=%s", self._settings.host, self._settings.name)

    @property
    def name(self) -> str:
        return self._settings.name

    @property
    def engine(self) -> AsyncEngine:
        if self._engine is None:
            raise RuntimeError("Database.connect() has not been called")
        return self._engine

    async def ping(self) -> None:
        async with self.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    async def close(self) -> None:
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None
            logger.info("Database engine disposed")
