"""
Extraction records: one per extraction run of a document, with the engine,
attempts, status, the nested result, the flat fields with confidence, usage
(pages, tokens, cost) and, internally, the error detail. A re-extract adds a
record; the document points at its latest successful one. Deleted with the
document.
"""

from __future__ import annotations

from typing import Any

from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument

from src.common.db.repository import Document, Repository, new_id, utcnow

EXTRACTION_INDEXES: dict[str, list[IndexModel]] = {
    "extractions": [
        IndexModel([("document_id", ASCENDING), ("_id", DESCENDING)], name="document"),
    ],
}


class ExtractionRepository(Repository):
    collection_name = "extractions"

    async def create(self, record: dict[str, Any]) -> Document:
        document = {"_id": new_id("ext"), **record, "created_at": utcnow()}
        await self.collection.insert_one(document)
        return document

    async def get(self, extraction_id: str) -> Document | None:
        return await self.collection.find_one({"_id": extraction_id})

    async def apply_correction(
        self, extraction_id: str, *, revision: int, values: dict[str, Any], audit: dict[str, Any]
    ) -> Document | None:
        """Write a correction only if nobody else wrote one since `revision`. None on a lost race."""
        current = {"$in": [0, None]} if revision == 0 else revision
        return await self.collection.find_one_and_update(
            {"_id": extraction_id, "revision": current},
            {"$set": {**values, "updated_at": utcnow()}, "$inc": {"revision": 1}, "$push": {"corrections": audit}},
            return_document=ReturnDocument.AFTER,
        )

    async def delete_for_document(self, document_id: str) -> int:
        result = await self.collection.delete_many({"document_id": document_id})
        return result.deleted_count
