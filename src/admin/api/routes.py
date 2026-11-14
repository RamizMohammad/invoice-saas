"""
Platform operators' API, for support and operations, across tenants:

    GET   /api/admin/tenants               tenants, newest first, with this month's pages
    GET   /api/admin/tenants/{id}
    PATCH /api/admin/tenants/{id}          {"status": "active"|"suspended", "plan": "<plan>"}
    GET   /api/admin/engine-stats?days=7   runs, outcomes, pages and cost per engine

Authenticated by `Authorization: Bearer <ADMIN__TOKEN>`, a platform secret
that no tenant user or API key can hold. Without ADMIN__TOKEN the routes
answer 404, as if they did not exist. These are the only reads that cross
tenants, and they live here, named for it, not in the tenant repositories.
"""

from __future__ import annotations

import hmac
from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from src.account.dependencies import ResourcesDep
from src.account.repositories.tenant_repository import TenantStatus
from src.billing.service import month_period
from src.common.context.request_context import RequestContext
from src.common.db.repository import utcnow
from src.common.errors.exceptions import BadRequestError, NotFoundError, UnauthorizedError
from src.common.resources import Resources

router = APIRouter()


async def require_admin(request: Request, resources: ResourcesDep) -> None:
    token = resources.settings.admin.token
    if token is None:
        raise NotFoundError()
    given = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(given.encode(), token.get_secret_value().encode()):
        raise UnauthorizedError()
    RequestContext.set_function_type("ADMIN")


Admin = Depends(require_admin)


class AdminTenant(BaseModel):
    id: str
    name: str
    status: str
    plan: str
    subscription_status: str | None
    created_at: Any
    pages_this_month: int


class AdminTenantList(BaseModel):
    items: list[AdminTenant]
    next_cursor: str | None


class AdminTenantUpdate(BaseModel):
    status: str | None = None
    plan: str | None = None


async def _pages_this_month(resources: Resources, tenant_ids: list[str]) -> dict[str, int]:
    start, end = month_period(utcnow())
    pipeline = [
        {"$match": {"tenant_id": {"$in": tenant_ids}, "billable": True, "created_at": {"$gte": start, "$lt": end}}},
        {"$group": {"_id": "$tenant_id", "pages": {"$sum": "$pages"}}},
    ]
    rows = await (await resources.mongo.database.usage_events.aggregate(pipeline)).to_list()
    return {row["_id"]: row["pages"] for row in rows}


def _tenant(record: dict, pages: dict[str, int]) -> AdminTenant:
    return AdminTenant(
        id=record["_id"],
        name=record["name"],
        status=record["status"],
        plan=record["plan"],
        subscription_status=(record.get("billing") or {}).get("subscription_status"),
        created_at=record["created_at"],
        pages_this_month=pages.get(record["_id"], 0),
    )


@router.get("/tenants", response_model=AdminTenantList, dependencies=[Admin])
async def list_tenants(
    resources: ResourcesDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: str | None = None,
    status: str | None = None,
) -> AdminTenantList:
    query: dict[str, Any] = {}
    if cursor:
        query["_id"] = {"$lt": cursor}
    if status:
        query["status"] = status
    records = await resources.mongo.database.tenants.find(query, sort=[("_id", -1)], limit=limit + 1).to_list()
    page = records[:limit]
    pages = await _pages_this_month(resources, [r["_id"] for r in page])
    return AdminTenantList(
        items=[_tenant(r, pages) for r in page], next_cursor=page[-1]["_id"] if len(records) > limit else None
    )


@router.get("/tenants/{tenant_id}", response_model=AdminTenant, dependencies=[Admin])
async def get_tenant(tenant_id: str, resources: ResourcesDep) -> AdminTenant:
    record = await resources.mongo.database.tenants.find_one({"_id": tenant_id})
    if record is None:
        raise NotFoundError("Tenant not found.")
    return _tenant(record, await _pages_this_month(resources, [tenant_id]))


@router.patch("/tenants/{tenant_id}", response_model=AdminTenant, dependencies=[Admin])
async def update_tenant(tenant_id: str, body: AdminTenantUpdate, resources: ResourcesDep) -> AdminTenant:
    values: dict[str, Any] = {}
    if body.status is not None:
        if body.status not in (TenantStatus.ACTIVE, TenantStatus.SUSPENDED):
            raise BadRequestError("status must be 'active' or 'suspended'.")
        values["status"] = body.status
    if body.plan is not None:
        if body.plan not in resources.settings.billing.plans:
            raise BadRequestError(f"Unknown plan '{body.plan}'.")
        values["plan"] = body.plan
    if not values:
        raise BadRequestError("Nothing to change.")
    result = await resources.mongo.database.tenants.update_one(
        {"_id": tenant_id}, {"$set": {**values, "updated_at": utcnow()}}
    )
    if result.matched_count == 0:
        raise NotFoundError("Tenant not found.")
    return await get_tenant(tenant_id, resources)


@router.get("/engine-stats", dependencies=[Admin])
async def engine_stats(resources: ResourcesDep, days: Annotated[int, Query(ge=1, le=90)] = 7) -> dict[str, Any]:
    since = utcnow() - timedelta(days=days)
    database = resources.mongo.database
    runs = await (
        await database.extractions.aggregate(
            [
                {"$match": {"created_at": {"$gte": since}}},
                {"$group": {"_id": {"engine": "$engine", "status": "$status"}, "runs": {"$sum": 1}}},
            ]
        )
    ).to_list()
    attempts = await (
        await database.extractions.aggregate(
            [
                {"$match": {"created_at": {"$gte": since}}},
                {"$unwind": "$engine_attempts"},
                {
                    "$group": {
                        "_id": {"engine": "$engine_attempts.engine", "outcome": "$engine_attempts.outcome"},
                        "count": {"$sum": 1},
                        "mean_ms": {"$avg": "$engine_attempts.duration_ms"},
                    }
                },
            ]
        )
    ).to_list()
    usage = await (
        await database.usage_events.aggregate(
            [
                {"$match": {"created_at": {"$gte": since}}},
                {
                    "$group": {
                        "_id": "$engine",
                        "pages": {"$sum": {"$cond": ["$billable", "$pages", 0]}},
                        "cost_usd": {"$sum": "$cost_usd"},
                        "tenants": {"$addToSet": "$tenant_id"},
                    }
                },
            ]
        )
    ).to_list()
    return {
        "since": since.isoformat(),
        "runs": [{**r["_id"], "runs": r["runs"]} for r in runs],
        "attempts": [{**a["_id"], "count": a["count"], "mean_ms": round(a["mean_ms"] or 0)} for a in attempts],
        "usage": [
            {"engine": u["_id"], "pages": u["pages"], "cost_usd": round(u["cost_usd"], 6), "tenants": len(u["tenants"])}
            for u in usage
        ],
    }
