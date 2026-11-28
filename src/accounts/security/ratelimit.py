"""
Fixed-window rate limiting on Redis, used against password guessing.

One counter per (scope, subject, minute). If Redis is unreachable the limiter
fails open and logs a warning: an outage of the limiter must not lock
everyone out.
"""

from __future__ import annotations

import logging
import time

from redis.asyncio import Redis

from src.common.errors.exceptions import RateLimitedError

logger = logging.getLogger(__name__)

_WINDOW_SECONDS = 60


class RateLimiter:
    def __init__(self, redis: Redis, *, enabled: bool = True) -> None:
        self._redis = redis
        self._enabled = enabled

    async def enforce(self, scope: str, subject: str, limit: int) -> None:
        if not self._enabled:
            return
        now = int(time.time())
        key = f"accounts:rl:{scope}:{subject}:{now // _WINDOW_SECONDS}"
        try:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.incr(key)
                pipe.expire(key, _WINDOW_SECONDS + 5)
                count, _ = await pipe.execute()
        except Exception as exc:
            logger.warning("Rate limiter unavailable, allowing request | scope=%s | detail=%s", scope, exc)
            return
        if count > limit:
            logger.info("Rate limit exceeded | scope=%s | limit=%d/min", scope, limit)
            raise RateLimitedError(
                "Too many attempts. Try again in a minute.",
                headers={"Retry-After": str(_WINDOW_SECONDS - now % _WINDOW_SECONDS)},
            )
