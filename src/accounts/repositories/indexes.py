"""MongoDB indexes for the accounts database, created at startup (idempotent)."""

from __future__ import annotations

from pymongo import ASCENDING, IndexModel

ACCOUNTS_INDEXES: dict[str, list[IndexModel]] = {
    "users": [
        IndexModel([("email", ASCENDING)], unique=True, name="email_unique"),
        IndexModel([("account_id", ASCENDING), ("created_at", ASCENDING)], name="account_members"),
    ],
    "refresh_tokens": [
        IndexModel([("token_hash", ASCENDING)], unique=True, name="token_hash_unique"),
        IndexModel([("user_id", ASCENDING)], name="user"),
        # Mongo deletes expired tokens on its own.
        IndexModel([("expires_at", ASCENDING)], expireAfterSeconds=0, name="expires_ttl"),
    ],
}
