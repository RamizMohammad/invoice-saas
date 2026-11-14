"""
Extraction records and usage events.

extractions   one record per extraction run of a document: engine, attempts,
              status, the nested result, the flat fields with confidence,
              usage and (internally) the error detail. A re-extract adds a
              record; the document points at its latest successful one.
              Deleted with the document.

usage_events  one event per finished run that read pages: what billing and
              /me usage are computed from. They carry no document content,
              so they are kept when a document is deleted.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pymongo import ASCENDING, DESCENDING, IndexModel

from src.common.db.repository import Document, TenantScopedRepository, new_id, utcnow

EXTRACTION_INDEXES: dict[str, list[IndexModel]] = {
    "extractions": [
        IndexModel([("tenant_id", ASCENDING), ("document_id", ASCENDING), ("_id", DESCENDING)], name="tenant_document"),
    ],
    "usage_events": [
        IndexModel([("tenant_id", ASCENDING), ("created_at", DESCENDING)], name="tenant_created"),
    ],
}


class ExtractionRepository(TenantScopedRepository):
    collection_name = "extractions"

    async def create(self, tenant_id: str, record: dict[str, Any]) -> Document:
        return await self._insert(tenant_id, {"_id": new_id("ext"), **record, "created_at": utcnow()})

    async def get(self, tenant_id: str, extraction_id: str) -> Document | None:
        return await self._find_one(tenant_id, {"_id": extraction_id})

    async def list_for_document(self, tenant_id: str, document_id: str, *, limit: int = 20) -> list[Document]:
        return await self._find_many(tenant_id, {"document_id": document_id}, sort=[("_id", DESCENDING)], limit=limit)

    async def update(self, tenant_id: str, extraction_id: str, update: dict[str, Any]) -> Document | None:
        return await self._update_one(tenant_id, {"_id": extraction_id}, update)

    async def apply_correction(
        self, tenant_id: str, extraction_id: str, *, revision: int, values: dict[str, Any], audit: dict[str, Any]
    ) -> Document | None:
        """Write a correction only if nobody else wrote one since `revision`. None on a lost race."""
        current = {"$in": [0, None]} if revision == 0 else revision
        return await self._update_one(
            tenant_id,
            {"_id": extraction_id, "revision": current},
            {"$set": {**values, "updated_at": utcnow()}, "$inc": {"revision": 1}, "$push": {"corrections": audit}},
        )

    async def delete_for_document(self, tenant_id: str, document_id: str) -> int:
        result = await self.collection.delete_many(self._scope(tenant_id, {"document_id": document_id}))
        return result.deleted_count


class UsageRepository(TenantScopedRepository):
    collection_name = "usage_events"

    async def record(self, tenant_id: str, event: dict[str, Any]) -> Document:
        return await self._insert(tenant_id, {"_id": new_id("use"), **event, "created_at": utcnow()})

    async def totals(self, tenant_id: str, start: datetime, end: datetime) -> dict[str, int]:
        """Billable requests (runs), pages and distinct documents in [start, end)."""
        pipeline = [
            {"$match": self._scope(tenant_id, {"billable": True, "created_at": {"$gte": start, "$lt": end}})},
            {
                "$group": {
                    "_id": None,
                    "requests": {"$sum": 1},
                    "pages": {"$sum": "$pages"},
                    "documents": {"$addToSet": "$document_id"},
                }
            },
            {"$project": {"requests": 1, "pages": 1, "documents": {"$size": "$documents"}}},
        ]
        rows = await (await self.collection.aggregate(pipeline)).to_list()
        if not rows:
            return {"requests": 0, "pages": 0, "documents": 0}
        return {"requests": rows[0]["requests"], "pages": rows[0]["pages"], "documents": rows[0]["documents"]}

    async def breakdown(self, tenant_id: str, start: datetime, end: datetime) -> list[dict[str, Any]]:
        """Per UTC day and engine: runs, billable pages, tokens and cost."""
        pipeline = [
            {"$match": self._scope(tenant_id, {"created_at": {"$gte": start, "$lt": end}})},
            {
                "$group": {
                    "_id": {
                        "day": {"$dateToString": {"format": "%Y-%m-%d", "date": "$created_at"}},
                        "engine": "$engine",
                        "doc_type": "$doc_type",
                    },
                    "runs": {"$sum": 1},
                    "pages": {"$sum": {"$cond": ["$billable", "$pages", 0]}},
                    "input_tokens": {"$sum": "$input_tokens"},
                    "output_tokens": {"$sum": "$output_tokens"},
                    "cost_usd": {"$sum": "$cost_usd"},
                }
            },
            {"$sort": {"_id.day": 1, "_id.engine": 1}},
        ]
        rows = await (await self.collection.aggregate(pipeline)).to_list()
        return [{**row["_id"], **{k: v for k, v in row.items() if k != "_id"}} for row in rows]
