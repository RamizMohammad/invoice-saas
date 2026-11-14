"""Tenants: one per customer organisation. The tenant id is its own scope."""

from __future__ import annotations

from typing import Any

from pymongo import ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase

from src.common.db.repository import Document, new_id, utcnow

DEFAULT_PLAN = "free"


class TenantStatus:
    ACTIVE = "active"
    SUSPENDED = "suspended"


class TenantRepository:
    collection_name = "tenants"

    def __init__(self, database: AsyncDatabase) -> None:
        self.collection = database[self.collection_name]

    async def create(self, name: str) -> Document:
        document = {
            "_id": new_id("ten"),
            "name": name,
            "plan": DEFAULT_PLAN,
            "status": TenantStatus.ACTIVE,
            "created_at": utcnow(),
        }
        await self.collection.insert_one(document)
        return document

    async def get(self, tenant_id: str) -> Document | None:
        return await self.collection.find_one({"_id": tenant_id})

    async def set_billing(self, tenant_id: str, values: dict[str, Any]) -> Document | None:
        """Set `plan` and/or `billing.*` fields (Stripe customer, subscription state)."""
        return await self.collection.find_one_and_update(
            {"_id": tenant_id}, {"$set": {**values, "updated_at": utcnow()}}, return_document=ReturnDocument.AFTER
        )

    async def find_by_stripe_customer(self, customer_id: str) -> Document | None:
        """Establishes the tenant for a Stripe webhook, like an API key prefix does for a request."""
        return await self.collection.find_one({"billing.stripe_customer_id": customer_id})

    async def delete(self, tenant_id: str) -> None:
        await self.collection.delete_one({"_id": tenant_id})
