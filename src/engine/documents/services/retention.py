"""
Document retention: the placeholder policy from phase 2, now applied.

RETENTION__DELETE_SOURCE_AFTER_DAYS=N removes the stored original of every
document older than N days, once a day (worker cron, 02:30 UTC). The
document record, its extraction results and usage stay; GET /fields keeps
working, a re-extract answers source_missing. Unset (the default) keeps
files until the user deletes them. Whether to keep files at all is still a
product decision; this only enforces whichever number is chosen.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from pymongo.asynchronous.database import AsyncDatabase

from src.common.config.settings import RetentionSettings
from src.common.db.repository import utcnow
from src.common.storage.base import StorageBackend
from src.engine.documents.services.document_service import document_prefix

logger = logging.getLogger(__name__)

BATCH = 500


async def apply_retention(database: AsyncDatabase, storage: StorageBackend, settings: RetentionSettings) -> int:
    days = settings.delete_source_after_days
    if days is None:
        return 0
    cutoff = utcnow() - timedelta(days=days)
    removed = 0
    while True:
        batch = await database.documents.find(
            {"created_at": {"$lt": cutoff}, "source_deleted_at": None, "active": True},
            projection={"_id": 1, "tenant_id": 1},
            limit=BATCH,
        ).to_list()
        if not batch:
            break
        for doc in batch:
            await storage.delete_prefix(document_prefix(doc["tenant_id"], doc["_id"]))
            await database.documents.update_one(
                {"_id": doc["_id"], "tenant_id": doc["tenant_id"]}, {"$set": {"source_deleted_at": utcnow()}}
            )
            removed += 1
        if len(batch) < BATCH:
            break
    logger.info("Retention applied | older_than_days=%d | sources_removed=%d", days, removed)
    return removed
