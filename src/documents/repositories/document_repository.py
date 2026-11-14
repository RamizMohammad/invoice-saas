from __future__ import annotations

from datetime import datetime
from typing import Any

from pymongo import ASCENDING, DESCENDING, IndexModel

from src.common.db.repository import Document, TenantScopedRepository, new_id, utcnow
from src.documents.models.document import DocumentStatus, allowed_sources

DOCUMENT_INDEXES: dict[str, list[IndexModel]] = {
    "documents": [
        IndexModel(
            [("tenant_id", ASCENDING), ("doc_type", ASCENDING), ("active", ASCENDING), ("_id", DESCENDING)],
            name="tenant_type_list",
        ),
        IndexModel(
            [("tenant_id", ASCENDING), ("doc_type", ASCENDING), ("status", ASCENDING), ("_id", DESCENDING)],
            name="tenant_type_status",
        ),
        # One live copy of the same file per tenant and type: re-uploads return the original.
        IndexModel(
            [("tenant_id", ASCENDING), ("doc_type", ASCENDING), ("sha256", ASCENDING)],
            unique=True,
            partialFilterExpression={"active": True},
            name="tenant_type_sha_unique_active",
        ),
    ],
}


class DocumentRepository(TenantScopedRepository):
    collection_name = "documents"

    @staticmethod
    def new_document_id() -> str:
        return new_id("doc")

    async def create(self, tenant_id: str, document: Document) -> Document:
        now = utcnow()
        return await self._insert(
            tenant_id,
            {
                **document,
                "status": DocumentStatus.UPLOADED,
                "active": True,
                "error": None,
                "latest_extraction_id": None,
                "source_deleted_at": None,
                "created_at": now,
                "updated_at": now,
                "deleted_at": None,
            },
        )

    async def get(self, tenant_id: str, doc_type: str, document_id: str) -> Document | None:
        return await self._find_one(tenant_id, {"_id": document_id, "doc_type": doc_type, "active": True})

    async def get_any_type(self, tenant_id: str, document_id: str) -> Document | None:
        return await self._find_one(tenant_id, {"_id": document_id, "active": True})

    async def find_by_hash(self, tenant_id: str, doc_type: str, sha256: str) -> Document | None:
        return await self._find_one(tenant_id, {"doc_type": doc_type, "sha256": sha256, "active": True})

    async def list(
        self,
        tenant_id: str,
        doc_type: str,
        *,
        limit: int,
        before_id: str | None = None,
        status: DocumentStatus | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
    ) -> list[Document]:
        query: dict[str, Any] = {"doc_type": doc_type, "active": True}
        if before_id:
            query["_id"] = {"$lt": before_id}
        if status:
            query["status"] = status
        if created_from or created_to:
            query["created_at"] = {
                **({"$gte": created_from} if created_from else {}),
                **({"$lt": created_to} if created_to else {}),
            }
        return await self._find_many(tenant_id, query, sort=[("_id", DESCENDING)], limit=limit)

    async def transition(
        self, tenant_id: str, document_id: str, target: DocumentStatus, fields: dict[str, Any] | None = None
    ) -> Document | None:
        """
        Atomically move to `target` only from a status that allows it.
        Returns None if the document is gone or in a status that cannot move there.
        """
        return await self._update_one(
            tenant_id,
            {"_id": document_id, "active": True, "status": {"$in": allowed_sources(target)}},
            {"$set": {**(fields or {}), "status": target, "updated_at": utcnow()}},
        )

    async def queue_for_extraction(
        self, tenant_id: str, doc_type: str, document_id: str, options: dict[str, Any]
    ) -> Document | None:
        """
        Move to queued from any status that allows it, counting the attempt.
        None if the document is gone or already queued/processing.
        """
        return await self._update_one(
            tenant_id,
            {
                "_id": document_id,
                "doc_type": doc_type,
                "active": True,
                "status": {"$in": allowed_sources(DocumentStatus.QUEUED)},
            },
            {
                "$set": {
                    "status": DocumentStatus.QUEUED,
                    "error": None,
                    "extraction_options": options,
                    "template_id": options.get("template_id"),
                    "updated_at": utcnow(),
                },
                "$inc": {"extraction_attempts": 1},
            },
        )

    async def requests_in_flight(self, tenant_id: str) -> int:
        """Documents queued or being processed: counted against the quota before they finish."""
        query = self._scope(tenant_id, {"active": True, "status": {"$in": ["queued", "processing"]}})
        return await self.collection.count_documents(query)

    async def soft_delete(self, tenant_id: str, doc_type: str, document_id: str) -> Document | None:
        return await self._update_one(
            tenant_id,
            {"_id": document_id, "doc_type": doc_type, "active": True},
            {"$set": {"deleted_at": utcnow(), "updated_at": utcnow()}, "$unset": {"active": ""}},
        )
