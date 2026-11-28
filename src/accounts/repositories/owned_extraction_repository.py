"""Ownership records: one row per extraction, naming its account and uploader."""

from __future__ import annotations

from sqlalchemy import delete, insert, select

from src.accounts.repositories.tables import owned_extractions
from src.common.db.repository import Document, Repository, utcnow

_c = owned_extractions.c


class OwnedExtractionRepository(Repository):
    async def create(
        self,
        *,
        extraction_id: str,
        account_id: str,
        uploaded_by: str | None,
        api_key_id: str | None,
        doc_type: str,
        filename: str,
        sha256: str,
    ) -> Document:
        values = {
            "id": extraction_id,
            "account_id": account_id,
            "uploaded_by": uploaded_by,
            "api_key_id": api_key_id,
            "doc_type": doc_type,
            "filename": filename,
            "sha256": sha256,
            "created_at": utcnow(),
        }
        return await self._insert(insert(owned_extractions).values(**values).returning(owned_extractions))

    async def get(self, account_id: str, extraction_id: str) -> Document | None:
        return await self._one(select(owned_extractions).where(_c.id == extraction_id, _c.account_id == account_id))

    async def find_by_hash(self, account_id: str, doc_type: str, sha256: str) -> Document | None:
        return await self._one(
            select(owned_extractions).where(_c.account_id == account_id, _c.doc_type == doc_type, _c.sha256 == sha256)
        )

    async def list(
        self, account_id: str, *, limit: int, before_id: str | None = None, doc_type: str | None = None
    ) -> list[Document]:
        query = select(owned_extractions).where(_c.account_id == account_id)
        if before_id:
            query = query.where(_c.id < before_id)
        if doc_type:
            query = query.where(_c.doc_type == doc_type)
        return await self._all(query.order_by(_c.id.desc()).limit(limit))

    async def delete(self, account_id: str, extraction_id: str) -> bool:
        statement = delete(owned_extractions).where(_c.id == extraction_id, _c.account_id == account_id)
        return await self._run(statement) == 1
