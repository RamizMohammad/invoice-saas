"""MongoDB indexes for the account module, created at startup (idempotent)."""

from __future__ import annotations

from pymongo import ASCENDING, DESCENDING, IndexModel

ACCOUNT_INDEXES: dict[str, list[IndexModel]] = {
    "tenants": [
        IndexModel(
            [("billing.stripe_customer_id", ASCENDING)],
            unique=True,
            partialFilterExpression={"billing.stripe_customer_id": {"$type": "string"}},
            name="stripe_customer_unique",
        ),
    ],
    "users": [
        IndexModel([("email", ASCENDING)], unique=True, name="email_unique"),
        IndexModel([("tenant_id", ASCENDING), ("created_at", DESCENDING)], name="tenant_created"),
    ],
    "refresh_tokens": [
        IndexModel([("token_hash", ASCENDING)], unique=True, name="token_hash_unique"),
        IndexModel([("tenant_id", ASCENDING), ("user_id", ASCENDING)], name="tenant_user"),
        # Mongo deletes expired tokens on its own.
        IndexModel([("expires_at", ASCENDING)], expireAfterSeconds=0, name="expires_ttl"),
    ],
    "api_keys": [
        IndexModel([("prefix", ASCENDING)], unique=True, name="prefix_unique"),
        IndexModel(
            [("tenant_id", ASCENDING), ("revoked_at", ASCENDING), ("created_at", DESCENDING)], name="tenant_active"
        ),
    ],
}
