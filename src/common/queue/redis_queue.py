"""
Job queue on Redis, via arq.

The API only enqueues; the worker (src/worker.py) consumes. Heavy work such as
OCR and model calls never runs inside the API process.
"""

from __future__ import annotations

import logging
from typing import Any

from arq import create_pool
from arq.connections import ArqRedis
from arq.connections import RedisSettings as ArqRedisSettings
from arq.jobs import Job

from src.common.config.settings import RedisSettings

logger = logging.getLogger(__name__)


def arq_redis_settings(settings: RedisSettings) -> ArqRedisSettings:
    return ArqRedisSettings.from_dsn(settings.url.get_secret_value())


class JobQueue:
    def __init__(self, settings: RedisSettings) -> None:
        self._settings = settings
        self._pool: ArqRedis | None = None

    async def connect(self) -> None:
        if self._pool is None:
            self._pool = await create_pool(
                arq_redis_settings(self._settings),
                default_queue_name=self._settings.queue_name,
            )
            logger.info("Job queue connected | queue=%s", self._settings.queue_name)

    @property
    def pool(self) -> ArqRedis:
        if self._pool is None:
            raise RuntimeError("JobQueue.connect() has not been called")
        return self._pool

    async def enqueue(self, function: str, *args: Any, job_id: str | None = None, **kwargs: Any) -> Job | None:
        """
        Enqueue a job. Passing a stable `job_id` makes enqueueing idempotent:
        arq returns None instead of creating a duplicate while that job exists.
        """
        return await self.pool.enqueue_job(function, *args, _job_id=job_id, **kwargs)

    async def ping(self) -> None:
        await self.pool.ping()

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.aclose()
            self._pool = None
            logger.info("Job queue closed")
