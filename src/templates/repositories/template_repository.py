from __future__ import annotations

from typing import Any

from pymongo import ASCENDING, DESCENDING, IndexModel

from src.common.db.repository import Document, TenantScopedRepository, new_id, utcnow

TEMPLATE_INDEXES: dict[str, list[IndexModel]] = {
    "templates": [
        IndexModel([("tenant_id", ASCENDING), ("doc_type", ASCENDING), ("_id", DESCENDING)], name="tenant_type"),
        # Template names are unique per tenant and document type.
        IndexModel(
            [("tenant_id", ASCENDING), ("doc_type", ASCENDING), ("name_key", ASCENDING)],
            unique=True,
            name="tenant_type_name_unique",
        ),
    ],
}


class TemplateRepository(TenantScopedRepository):
    collection_name = "templates"

    async def create(self, tenant_id: str, template: dict[str, Any]) -> Document:
        now = utcnow()
        return await self._insert(
            tenant_id,
            {
                "_id": new_id("tpl"),
                **template,
                "name_key": template["name"].casefold(),
                "created_at": now,
                "updated_at": now,
            },
        )

    async def get(self, tenant_id: str, template_id: str) -> Document | None:
        return await self._find_one(tenant_id, {"_id": template_id})

    async def list(self, tenant_id: str, doc_type: str | None) -> list[Document]:
        query = {"doc_type": doc_type} if doc_type else {}
        return await self._find_many(tenant_id, query, sort=[("_id", DESCENDING)], limit=200)

    async def get_default(self, tenant_id: str, doc_type: str) -> Document | None:
        return await self._find_one(tenant_id, {"doc_type": doc_type, "is_default": True})

    async def update(self, tenant_id: str, template_id: str, fields: dict[str, Any]) -> Document | None:
        if "name" in fields:
            fields = {**fields, "name_key": fields["name"].casefold()}
        return await self._update_one(tenant_id, {"_id": template_id}, {"$set": {**fields, "updated_at": utcnow()}})

    async def clear_default(self, tenant_id: str, doc_type: str, *, except_id: str | None = None) -> None:
        query: dict[str, Any] = {"doc_type": doc_type, "is_default": True}
        if except_id:
            query["_id"] = {"$ne": except_id}
        await self.collection.update_many(self._scope(tenant_id, query), {"$set": {"is_default": False}})

    async def delete(self, tenant_id: str, template_id: str) -> bool:
        result = await self.collection.delete_one(self._scope(tenant_id, {"_id": template_id}))
        return result.deleted_count == 1
