"""
The extraction service's table metadata. Each module declares its tables on it.

PostgreSQL connection manager (SQLAlchemy async engine on asyncpg).

One engine per process, created in the app or worker lifespan and disposed on
shutdown. Repositories receive the Database; they never build engines.
Tables are created by migrations (`alembic -n extraction upgrade head`), not
at startup.

Repository base and id helpers.

Each repository owns one table and returns plain dicts (column name -> value),
so services never see SQLAlchemy. There is no tenant scoping in the
extraction service: it is the same for every caller.

Shared Alembic runner for both apps' migrations/<app>/env.py.

The database URL comes from `config.attributes["url"]` when a caller (tests)
passes one, otherwise from DATABASE__URL (shared; the accounts
app uses its own database on that server). Only the database settings are read, so running migrations does
not need the app's other secrets.
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from alembic import context
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import Executable, MetaData, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from src.common.config import DatabaseSettings

# ---- metadata ------------------------------------------------------------------


NAMING = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

metadata = MetaData(naming_convention=NAMING)


# ---- database ------------------------------------------------------------------


logger = logging.getLogger(__name__)


def _json_default(value: Any) -> Any:
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    raise TypeError(f"{type(value).__name__} is not JSON serialisable")


def json_dumps(value: Any) -> str:
    return json.dumps(value, default=_json_default)


def _connect_args(settings: DatabaseSettings) -> dict[str, Any]:
    args: dict[str, Any] = {"timeout": settings.connect_timeout_seconds}
    if settings.search_path:
        args["server_settings"] = {"search_path": settings.search_path}
    return args


def build_engine(settings: DatabaseSettings, *, database: str | None = None, **kwargs: Any) -> AsyncEngine:
    return create_async_engine(
        settings.engine_url(database=database),
        pool_size=settings.pool_size,
        max_overflow=settings.max_overflow,
        pool_timeout=settings.pool_timeout_seconds,
        pool_pre_ping=True,
        connect_args=_connect_args(settings),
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


# ---- repository ----------------------------------------------------------------


Document = dict[str, Any]


class DuplicateError(Exception):
    """A unique constraint rejected the write (e.g. the same file uploaded twice at once)."""


def new_id(prefix: str) -> str:
    """Prefixed, time-ordered id, e.g. `doc_019a4c3e2f10a1b2c3d4e5f6`: 12 hex of milliseconds, 12 random."""
    return f"{prefix}_{time.time_ns() // 1_000_000:012x}{secrets.token_hex(6)}"


def utcnow() -> datetime:
    return datetime.now(UTC)


def _as_dict(row: Any) -> Document | None:
    return dict(row._mapping) if row is not None else None


class Repository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def _one(self, statement: Executable) -> Document | None:
        """Run a statement and return its first row (or None). Commits."""
        async with self.database.engine.begin() as connection:
            result = await connection.execute(statement)
            return _as_dict(result.first())

    async def _all(self, statement: Executable) -> list[Document]:
        async with self.database.engine.connect() as connection:
            result = await connection.execute(statement)
            return [dict(row._mapping) for row in result]

    async def _run(self, statement: Executable) -> int:
        """Run a write and return the number of rows it touched. Commits."""
        async with self.database.engine.begin() as connection:
            result = await connection.execute(statement)
            return result.rowcount

    async def _insert(self, statement: Executable) -> Document:
        try:
            row = await self._one(statement)
        except IntegrityError as exc:
            if getattr(exc.orig, "sqlstate", None) == "23505" or "unique" in str(exc.orig).lower():
                raise DuplicateError(str(exc.orig)) from exc
            raise
        assert row is not None
        return row


def only(fields: Mapping[str, Any], allowed: set[str]) -> dict[str, Any]:
    """Guard against writing a key that is not a column."""
    unknown = set(fields) - allowed
    if unknown:
        raise ValueError(f"Unknown columns: {sorted(unknown)}")
    return dict(fields)


# ---- migrations ----------------------------------------------------------------


def database_settings(**overrides: Any) -> DatabaseSettings:
    """DATABASE__* only, e.g. database_settings(search_path="accounts")."""

    class _Only(BaseSettings):
        model_config = SettingsConfigDict(
            env_file=".env", env_nested_delimiter="__", env_ignore_empty=True, extra="ignore"
        )
        database: DatabaseSettings = Field(default_factory=DatabaseSettings)

    return _Only().database.model_copy(update=overrides)


def run_migrations(metadata: MetaData, settings: DatabaseSettings) -> None:
    url: str = context.config.attributes.get("url") or settings.engine_url().render_as_string(hide_password=False)
    schema = settings.search_path
    # Each app keeps its alembic_version in its own schema (public for the extraction service).
    options: dict[str, Any] = {"target_metadata": metadata, "compare_type": True, "version_table_schema": schema}

    if context.is_offline_mode():
        context.configure(url=url, literal_binds=True, **options)
        with context.begin_transaction():
            context.run_migrations()
        return

    def _run(connection: Connection) -> None:
        if schema:
            quoted = '"' + schema.replace('"', '""') + '"'
            connection.execute(text(f"CREATE SCHEMA IF NOT EXISTS {quoted}"))
            connection.commit()
            connection.dialect.default_schema_name = schema
        context.configure(connection=connection, **options)
        with context.begin_transaction():
            context.run_migrations()

    async def _online() -> None:
        engine = create_async_engine(url, poolclass=NullPool, connect_args=_connect_args(settings))
        async with engine.connect() as connection:
            await connection.run_sync(_run)
        await engine.dispose()

    asyncio.run(_online())
