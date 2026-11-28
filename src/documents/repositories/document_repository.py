from __future__ import annotations

from typing import Any

from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument

from src.common.db.repository import Document, Repository, new_id, utcnow
from src.documents.models.document import DocumentStatus, allowed_sources

DOCUMENT_INDEXES: dict[str, list[IndexModel]] = {
    "documents": [
        IndexModel([("active", ASCENDING), ("_id", DESCENDING)], name="active_list"),
        IndexModel([("doc_type", ASCENDING), ("active", ASCENDING), ("_id", DESCENDING)], name="type_list"),
        # One live copy of the same file per type: re-uploads return the original.
        IndexModel(
            [("doc_type", ASCENDING), ("sha256", ASCENDING)],
            unique=True,
            partialFilterExpression={"active": True},
            name="type_sha_unique_active",
        ),
    ],
}


class DocumentRepository(Repository):
    collection_name = "documents"

    @staticmethod
    def new_document_id() -> str:
        return new_id("doc")

    async def create(self, document: Document) -> Document:
        now = utcnow()
        record = {
            **document,
            "status": DocumentStatus.UPLOADED,
            "active": True,
            "error": None,
            "latest_extraction_id": None,
            "source_deleted_at": None,
            "created_at": now,
            "updated_at": now,
            "deleted_at": None,
        }
        await self.collection.insert_one(record)
        return record

    async def get(self, document_id: str) -> Document | None:
        return await self.collection.find_one({"_id": document_id, "active": True})

    async def find_by_hash(self, doc_type: str, sha256: str) -> Document | None:
        return await self.collection.find_one({"doc_type": doc_type, "sha256": sha256, "active": True})

    async def list(
        self,
        *,
        limit: int,
        doc_type: str | None = None,
        before_id: str | None = None,
        statuses: list[DocumentStatus] | None = None,
    ) -> list[Document]:
        query: dict[str, Any] = {"active": True}
        if doc_type:
            query["doc_type"] = doc_type
        if before_id:
            query["_id"] = {"$lt": before_id}
        if statuses:
            query["status"] = {"$in": [str(s) for s in statuses]}
        return await self.collection.find(query, sort=[("_id", DESCENDING)], limit=limit).to_list()

    async def _update(self, query: dict[str, Any], update: dict[str, Any]) -> Document | None:
        return await self.collection.find_one_and_update(query, update, return_document=ReturnDocument.AFTER)

    async def transition(
        self, document_id: str, target: DocumentStatus, fields: dict[str, Any] | None = None
    ) -> Document | None:
        """
        Atomically move to `target` only from a status that allows it.
        Returns None if the document is gone or in a status that cannot move there.
        """
        return await self._update(
            {"_id": document_id, "active": True, "status": {"$in": allowed_sources(target)}},
            {"$set": {**(fields or {}), "status": target, "updated_at": utcnow()}},
        )

    async def queue_for_extraction(self, document_id: str, options: dict[str, Any]) -> Document | None:
        """
        Move to queued from any status that allows it, counting the attempt.
        None if the document is gone or already queued/processing.
        """
        return await self._update(
            {"_id": document_id, "active": True, "status": {"$in": allowed_sources(DocumentStatus.QUEUED)}},
            {
                "$set": {
                    "status": DocumentStatus.QUEUED,
                    "error": None,
                    "extraction_options": options,
                    "updated_at": utcnow(),
                },
                "$inc": {"extraction_attempts": 1},
            },
        )

    async def soft_delete(self, document_id: str) -> Document | None:
        return await self._update(
            {"_id": document_id, "active": True},
            {"$set": {"deleted_at": utcnow(), "updated_at": utcnow()}, "$unset": {"active": ""}},
        )
