"""
Document retention: the placeholder policy from phase 2, now applied.

RETENTION__DELETE_SOURCE_AFTER_DAYS=N removes the stored original of every
document older than N days, once a day (worker cron, 02:30 UTC). The
document record and its extraction results stay, so the result can still
be read; a re-extract answers source_missing. Unset (the default) keeps
files until they are deleted through the API. Whether to keep files at all is still a
product decision; this only enforces whichever number is chosen.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from src.common.config.settings import RetentionSettings
from src.common.db.repository import utcnow
from src.common.storage.base import StorageBackend
from src.documents.repositories.document_repository import DocumentRepository
from src.documents.services.document_service import document_prefix

logger = logging.getLogger(__name__)

BATCH = 500


async def apply_retention(documents: DocumentRepository, storage: StorageBackend, settings: RetentionSettings) -> int:
    days = settings.delete_source_after_days
    if days is None:
        return 0
    cutoff = utcnow() - timedelta(days=days)
    removed = 0
    while True:
        batch = await documents.with_source_older_than(cutoff, BATCH)
        for document_id in batch:
            await storage.delete_prefix(document_prefix(document_id))
            await documents.mark_source_deleted(document_id)
            removed += 1
        if len(batch) < BATCH:
            break
    logger.info("Retention applied | older_than_days=%d | sources_removed=%d", days, removed)
    return removed
