"""Create every module's MongoDB indexes at startup. Safe to run on every boot."""

from __future__ import annotations

import logging
from collections.abc import Mapping

from pymongo import IndexModel
from pymongo.asynchronous.database import AsyncDatabase

logger = logging.getLogger(__name__)


async def ensure_indexes(database: AsyncDatabase, specs: Mapping[str, list[IndexModel]]) -> None:
    for collection, indexes in specs.items():
        if indexes:
            await database[collection].create_indexes(indexes)
    logger.info("Indexes ensured | collections=%d", len(specs))
