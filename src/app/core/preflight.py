"""
Check a deploy before it replaces the running containers.

    python -m src.app.core.preflight

Loads both apps' settings from the environment, then connects to Postgres and Redis
the way the app container will. Prints one line per check and exits 1 on the first
failure, so a bad .env or an unreachable server stops the deploy with a clear reason
instead of crashing the new containers.
"""

from __future__ import annotations

import asyncio

import asyncpg
from pydantic import ValidationError
from redis.asyncio import Redis


def _fail(check: str, exc: BaseException) -> int:
    detail = str(exc).strip().replace("\n", " | ")
    print(f"FAIL {check}: {type(exc).__name__}: {detail}", flush=True)
    return 1


async def _run() -> int:
    from src.app.accounts.settings import get_accounts_settings
    from src.app.core.queue import arq_redis_settings
    from src.common.config import get_settings

    try:
        settings = get_settings()
    except ValidationError as exc:
        return _fail("settings (.env)", exc)
    print(f"ok   settings: environment={settings.app.environment.value}", flush=True)

    try:
        accounts = get_accounts_settings()
    except ValidationError as exc:
        return _fail("accounts settings (.env)", exc)
    print("ok   accounts settings", flush=True)

    db = settings.database
    try:
        conn = await asyncpg.connect(db.dsn(database="postgres"), timeout=db.connect_timeout_seconds)
        await conn.close()
    except Exception as exc:
        return _fail(f"postgres {db.host}:{db.port}", exc)
    print(f"ok   postgres {db.host}:{db.port} (databases {db.name}, {accounts.database.name})", flush=True)

    try:
        arq_redis_settings(settings.redis)
        redis = Redis.from_url(settings.redis.url.get_secret_value(), socket_connect_timeout=5)
        try:
            await redis.ping()
        finally:
            await redis.aclose()
    except Exception as exc:
        return _fail(f"redis {settings.redis.host}:{settings.redis.port}", exc)
    print(f"ok   redis {settings.redis.host}:{settings.redis.port}", flush=True)
    return 0


def main() -> int:
    return asyncio.run(_run())


if __name__ == "__main__":
    raise SystemExit(main())
