"""
Create the extraction and accounts databases on an existing Postgres server, if missing.

    python -m src.app.core.ensure_databases

Run before the migrations (the app container does). Connects with DATABASE__URL from the
environment (both databases are on that server), to the server's `postgres` database; the user
needs CREATEDB, or create the two databases yourself and this does nothing. Existing
databases are left as they are.
"""

from __future__ import annotations

import asyncio
import sys

import asyncpg

from src.app.accounts.settings import get_accounts_settings
from src.common.config import DatabaseSettings, get_settings


async def _ensure(db: DatabaseSettings) -> str:
    timeout = db.connect_timeout_seconds
    try:
        conn = await asyncpg.connect(db.dsn(), timeout=timeout)
    except asyncpg.InvalidCatalogNameError:
        pass
    else:
        await conn.close()
        return f"{db.name}: exists"
    conn = await asyncpg.connect(db.dsn(database="postgres"), timeout=timeout)
    try:
        # Identifiers can't be bound as parameters; quote the name.
        await conn.execute(f'CREATE DATABASE "{db.name.replace(chr(34), chr(34) * 2)}"')
    except asyncpg.DuplicateDatabaseError:
        return f"{db.name}: exists"
    finally:
        await conn.close()
    return f"{db.name}: created"


async def main() -> int:
    for db in (get_settings().database, get_accounts_settings().database):
        try:
            print(f"database {await _ensure(db)} on {db.host}:{db.port}")
        except (OSError, asyncpg.PostgresError) as exc:
            print(f"database {db.name} on {db.host}:{db.port}: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
