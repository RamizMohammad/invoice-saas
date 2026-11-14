"""
webhook_endpoints    a tenant's registered receivers, with their signing secret
webhook_deliveries   one per (event, endpoint): the exact body sent and every
                     attempt; removed by Mongo 30 days after creation
"""

from __future__ import annotations

from typing import Any

from pymongo import ASCENDING, DESCENDING, IndexModel

from src.common.db.repository import Document, TenantScopedRepository, new_id, utcnow

DELIVERY_RETENTION_SECONDS = 30 * 24 * 3600

WEBHOOK_INDEXES: dict[str, list[IndexModel]] = {
    "webhook_endpoints": [
        IndexModel([("tenant_id", ASCENDING), ("active", ASCENDING), ("events", ASCENDING)], name="tenant_active"),
    ],
    "webhook_deliveries": [
        IndexModel([("tenant_id", ASCENDING), ("endpoint_id", ASCENDING), ("_id", DESCENDING)], name="tenant_endpoint"),
        IndexModel([("created_at", ASCENDING)], expireAfterSeconds=DELIVERY_RETENTION_SECONDS, name="created_ttl"),
    ],
}


class WebhookEndpointRepository(TenantScopedRepository):
    collection_name = "webhook_endpoints"

    async def create(self, tenant_id: str, values: dict[str, Any]) -> Document:
        now = utcnow()
        return await self._insert(tenant_id, {"_id": new_id("whk"), **values, "created_at": now, "updated_at": now})

    async def get(self, tenant_id: str, endpoint_id: str) -> Document | None:
        return await self._find_one(tenant_id, {"_id": endpoint_id})

    async def list(self, tenant_id: str) -> list[Document]:
        return await self._find_many(tenant_id, sort=[("_id", ASCENDING)], limit=100)

    async def count(self, tenant_id: str) -> int:
        return await self.collection.count_documents(self._scope(tenant_id))

    async def subscribed(self, tenant_id: str, event: str) -> list[Document]:
        return await self._find_many(tenant_id, {"active": True, "events": event}, limit=100)

    async def update(self, tenant_id: str, endpoint_id: str, values: dict[str, Any]) -> Document | None:
        return await self._update_one(tenant_id, {"_id": endpoint_id}, {"$set": {**values, "updated_at": utcnow()}})

    async def delete(self, tenant_id: str, endpoint_id: str) -> bool:
        result = await self.collection.delete_one(self._scope(tenant_id, {"_id": endpoint_id}))
        return result.deleted_count == 1


class WebhookDeliveryRepository(TenantScopedRepository):
    collection_name = "webhook_deliveries"

    async def create(self, tenant_id: str, values: dict[str, Any]) -> Document:
        return await self._insert(
            tenant_id,
            {
                "_id": new_id("whd"),
                **values,
                "status": "pending",
                "attempts": [],
                "next_attempt_at": utcnow(),
                "delivered_at": None,
                "created_at": utcnow(),
            },
        )

    async def get(self, tenant_id: str, delivery_id: str) -> Document | None:
        return await self._find_one(tenant_id, {"_id": delivery_id})

    async def list_for_endpoint(self, tenant_id: str, endpoint_id: str, *, limit: int = 50) -> list[Document]:
        return await self._find_many(tenant_id, {"endpoint_id": endpoint_id}, sort=[("_id", DESCENDING)], limit=limit)

    async def record_attempt(
        self, tenant_id: str, delivery_id: str, attempt: dict[str, Any], values: dict[str, Any]
    ) -> Document | None:
        """Append an attempt, only while the delivery is still pending (a duplicate job does nothing)."""
        return await self._update_one(
            tenant_id,
            {"_id": delivery_id, "status": "pending"},
            {"$push": {"attempts": attempt}, "$set": values},
        )
