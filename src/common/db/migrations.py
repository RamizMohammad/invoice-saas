"""
Shared Alembic runner for both apps' migrations/<app>/env.py.

The database URL comes from `config.attributes["url"]` when a caller (tests)
passes one, otherwise from the app's own DATABASE__* / ACCOUNTS_DATABASE__*
variables. Only the database settings are read, so running migrations does
not need the app's other secrets.
"""

from __future__ import annotations

import asyncio

from alembic import context
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import MetaData
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from src.common.config.settings import DatabaseSettings


def database_settings(env_prefix: str, default_name: str) -> DatabaseSettings:
    class _Only(BaseSettings):
        model_config = SettingsConfigDict(
            env_prefix=env_prefix, env_file=".env", env_nested_delimiter="__", extra="ignore"
        )
        database: DatabaseSettings = Field(default_factory=lambda: DatabaseSettings(name=default_name))

    return _Only().database


def run_migrations(metadata: MetaData, settings: DatabaseSettings) -> None:
    url: str = context.config.attributes.get("url") or settings.url().render_as_string(hide_password=False)

    if context.is_offline_mode():
        context.configure(url=url, target_metadata=metadata, literal_binds=True, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
        return

    def _run(connection: Connection) -> None:
        context.configure(connection=connection, target_metadata=metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()

    async def _online() -> None:
        engine = create_async_engine(url, poolclass=NullPool)
        async with engine.connect() as connection:
            await connection.run_sync(_run)
        await engine.dispose()

    asyncio.run(_online())
