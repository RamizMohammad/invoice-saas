"""
The accounts app's tables, on their own metadata (migrations/accounts).

Accounts: one per customer organisation. Users belong to exactly one account.

Users. Emails are unique across all accounts, so login needs only the email.

Usage events: one per counted upload.

A slot is reserved before the upload is forwarded, under a per-account
transaction lock, so concurrent uploads cannot go past the limit. The slot
is filled in once the extraction service accepts the file, or released if
it does not.

Ownership records: one row per extraction, naming its account and uploader.

Razorpay webhook events already applied, so a retried delivery is applied once.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    delete,
    exists,
    func,
    insert,
    or_,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert

from src.app.accounts.roles import AccountStatus
from src.app.core.db import NAMING, Document, Repository, new_id, only, utcnow

# ---- tables --------------------------------------------------------------------


metadata = MetaData(naming_convention=NAMING)

accounts = Table(
    "accounts",
    metadata,
    Column("id", String(40), primary_key=True),
    Column("name", String(160), nullable=False),
    Column("status", String(16), nullable=False),
    # Sets the monthly document limit (ACCOUNTS_PLANS__MONTHLY_DOCUMENTS).
    Column("plan", String(32), nullable=False, server_default=text("'free'")),
    Column("created_at", DateTime(timezone=True), nullable=False),
    # The Razorpay subscription behind a paid plan. `subscription_plan` is the plan it buys;
    # `plan` changes to it once Razorpay reports the subscription active.
    Column("subscription_id", String(40), unique=True),
    Column("subscription_plan", String(32)),
    Column("subscription_status", String(24)),
    Column("subscription_current_end", DateTime(timezone=True)),
)

users = Table(
    "users",
    metadata,
    Column("id", String(40), primary_key=True),
    Column("account_id", String(40), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
    # Unique across all accounts, so login needs only the email. Stored lower-case.
    Column("email", String(320), nullable=False, unique=True),
    Column("name", String(120), nullable=False),
    Column("password_hash", String(255), nullable=False),
    Column("role", String(16), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("last_login_at", DateTime(timezone=True)),
    Index("ix_users_account_members", "account_id", "created_at"),
)

refresh_tokens = Table(
    "refresh_tokens",
    metadata,
    Column("id", String(40), primary_key=True),
    Column("user_id", String(40), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("token_hash", String(64), nullable=False, unique=True),
    Column("expires_at", DateTime(timezone=True), nullable=False, index=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("revoked_at", DateTime(timezone=True)),
    Column("replaced_by", String(40)),
)

# Keys for the customer API. Only an HMAC of the key is stored; the prefix,
# kept in clear, finds the row.
api_keys = Table(
    "api_keys",
    metadata,
    Column("id", String(40), primary_key=True),
    Column("account_id", String(40), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
    Column("name", String(80), nullable=False),
    Column("prefix", String(16), nullable=False, unique=True),
    Column("key_hash", String(64), nullable=False),
    Column("created_by", String(40), ForeignKey("users.id", ondelete="SET NULL")),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("last_used_at", DateTime(timezone=True)),
    Column("revoked_at", DateTime(timezone=True)),
    Index("ix_api_keys_account", "account_id", "created_at"),
)

# One row per counted upload. Monthly usage is counted from here.
usage_events = Table(
    "usage_events",
    metadata,
    Column("id", String(40), primary_key=True),
    Column("account_id", String(40), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
    # Set once the extraction service accepted the upload.
    Column("extraction_id", String(40)),
    Column("user_id", String(40)),
    Column("api_key_id", String(40)),
    Column("doc_type", String(64), nullable=False),
    Column("pages", Integer, nullable=False, server_default=text("0")),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Index("ix_usage_events_account_time", "account_id", "created_at"),
)

# Which account owns which extraction. The extraction itself (file, status,
# result) lives in the extraction service; this is only the ownership record.
owned_extractions = Table(
    "extractions",
    metadata,
    # The extraction service's id (doc_...).
    Column("id", String(40), primary_key=True),
    Column("account_id", String(40), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
    # Who uploaded it: a dashboard user, or an API key for the customer API.
    Column("uploaded_by", String(40), ForeignKey("users.id", ondelete="SET NULL")),
    Column("api_key_id", String(40), ForeignKey("api_keys.id", ondelete="SET NULL")),
    Column("doc_type", String(64), nullable=False),
    Column("filename", String(255), nullable=False),
    Column("sha256", String(64), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Index("ix_extractions_account_list", "account_id", text("id DESC")),
    # The same file uploaded twice in one account is one extraction.
    Index("uq_extractions_account_file", "account_id", "doc_type", "sha256", unique=True),
)

# Razorpay webhook events already applied (Razorpay retries, and may send one twice).
billing_events = Table(
    "billing_events",
    metadata,
    Column("id", String(64), primary_key=True),
    Column("event", String(64), nullable=False),
    Column("subscription_id", String(40)),
    Column("created_at", DateTime(timezone=True), nullable=False),
)


# ---- account -------------------------------------------------------------------


class AccountRepository(Repository):
    async def create(self, name: str, *, plan: str) -> Document:
        values = {
            "id": new_id("acc"),
            "name": name,
            "status": AccountStatus.ACTIVE,
            "plan": plan,
            "created_at": utcnow(),
        }
        return await self._insert(insert(accounts).values(**values).returning(accounts))

    async def get(self, account_id: str) -> Document | None:
        return await self._one(select(accounts).where(accounts.c.id == account_id))

    async def set_plan(self, account_id: str, plan: str) -> Document | None:
        return await self._one(
            update(accounts).where(accounts.c.id == account_id).values(plan=plan).returning(accounts)
        )

    async def get_by_subscription(self, subscription_id: str) -> Document | None:
        return await self._one(select(accounts).where(accounts.c.subscription_id == subscription_id))

    async def update_billing(self, account_id: str, **values: Any) -> Document | None:
        """Sets any of plan, subscription_id, subscription_plan, subscription_status, subscription_current_end."""
        allowed = {"plan", "subscription_id", "subscription_plan", "subscription_status", "subscription_current_end"}
        unknown = set(values) - allowed
        if unknown:
            raise ValueError(f"Not billing columns: {sorted(unknown)}")
        return await self._one(update(accounts).where(accounts.c.id == account_id).values(**values).returning(accounts))

    async def delete(self, account_id: str) -> None:
        await self._run(delete(accounts).where(accounts.c.id == account_id))


# ---- user ----------------------------------------------------------------------


_users_c = users.c
_UPDATABLE = {"name", "password_hash", "role", "last_login_at"}


class UserRepository(Repository):
    async def create(self, account_id: str, *, email: str, name: str, password_hash: str, role: str) -> Document:
        values = {
            "id": new_id("usr"),
            "account_id": account_id,
            "email": email,
            "name": name,
            "password_hash": password_hash,
            "role": role,
            "created_at": utcnow(),
        }
        return await self._insert(insert(users).values(**values).returning(users))

    async def get(self, user_id: str) -> Document | None:
        return await self._one(select(users).where(_users_c.id == user_id))

    async def get_member(self, account_id: str, user_id: str) -> Document | None:
        return await self._one(select(users).where(_users_c.id == user_id, _users_c.account_id == account_id))

    async def find_by_email(self, email: str) -> Document | None:
        return await self._one(select(users).where(_users_c.email == email))

    async def email_exists(self, email: str) -> bool:
        row = await self._one(select(exists().where(_users_c.email == email).label("found")))
        return bool(row and row["found"])

    async def list_members(self, account_id: str) -> list[Document]:
        return await self._all(
            select(users).where(_users_c.account_id == account_id).order_by(_users_c.created_at, _users_c.id)
        )

    async def update(self, user_id: str, fields: dict[str, Any]) -> Document | None:
        return await self._one(
            update(users).where(_users_c.id == user_id).values(**only(fields, _UPDATABLE)).returning(users)
        )

    async def delete_member(self, account_id: str, user_id: str) -> bool:
        return await self._run(delete(users).where(_users_c.id == user_id, _users_c.account_id == account_id)) == 1


# ---- refresh token -------------------------------------------------------------


_refresh_tokens_c = refresh_tokens.c


class RefreshTokenRepository(Repository):
    async def create(self, *, user_id: str, token_hash: str, expires_at: datetime) -> Document:
        # Expired tokens of this user are no use to anyone; clear them as we go.
        await self._run(
            delete(refresh_tokens).where(_refresh_tokens_c.user_id == user_id, _refresh_tokens_c.expires_at <= utcnow())
        )
        values = {
            "id": new_id("rft"),
            "user_id": user_id,
            "token_hash": token_hash,
            "expires_at": expires_at,
            "created_at": utcnow(),
        }
        return await self._insert(insert(refresh_tokens).values(**values).returning(refresh_tokens))

    async def find_by_hash(self, token_hash: str) -> Document | None:
        return await self._one(select(refresh_tokens).where(_refresh_tokens_c.token_hash == token_hash))

    async def revoke(self, token_id: str, *, replaced_by: str | None = None) -> Document | None:
        """Revoke one token. Returns None when it was already revoked (lost a race)."""
        return await self._one(
            update(refresh_tokens)
            .where(_refresh_tokens_c.id == token_id, _refresh_tokens_c.revoked_at.is_(None))
            .values(revoked_at=utcnow(), replaced_by=replaced_by)
            .returning(refresh_tokens)
        )

    async def revoke_all_for_user(self, user_id: str) -> int:
        return await self._run(
            update(refresh_tokens)
            .where(_refresh_tokens_c.user_id == user_id, _refresh_tokens_c.revoked_at.is_(None))
            .values(revoked_at=utcnow())
        )


# ---- api key -------------------------------------------------------------------


_api_keys_c = api_keys.c


class ApiKeyRepository(Repository):
    async def create(self, account_id: str, *, name: str, prefix: str, key_hash: str, created_by: str) -> Document:
        values = {
            "id": new_id("key"),
            "account_id": account_id,
            "name": name,
            "prefix": prefix,
            "key_hash": key_hash,
            "created_by": created_by,
            "created_at": utcnow(),
        }
        return await self._insert(insert(api_keys).values(**values).returning(api_keys))

    async def list_active(self, account_id: str) -> list[Document]:
        return await self._all(
            select(api_keys)
            .where(_api_keys_c.account_id == account_id, _api_keys_c.revoked_at.is_(None))
            .order_by(_api_keys_c.created_at.desc(), _api_keys_c.id.desc())
        )

    async def count_active(self, account_id: str) -> int:
        row = await self._one(
            select(func.count().label("n")).where(
                _api_keys_c.account_id == account_id, _api_keys_c.revoked_at.is_(None)
            )
        )
        return int(row["n"]) if row else 0

    async def revoke(self, account_id: str, key_id: str) -> Document | None:
        return await self._one(
            update(api_keys)
            .where(_api_keys_c.id == key_id, _api_keys_c.account_id == account_id, _api_keys_c.revoked_at.is_(None))
            .values(revoked_at=utcnow())
            .returning(api_keys)
        )

    async def find_by_prefix(self, prefix: str) -> Document | None:
        """Establishes the account for a customer API call."""
        return await self._one(select(api_keys).where(_api_keys_c.prefix == prefix))

    async def touch_last_used(self, key_id: str, *, older_than: datetime) -> None:
        """Record use at most once per window, so a busy key is not a write per request."""
        await self._run(
            update(api_keys)
            .where(
                _api_keys_c.id == key_id, or_(_api_keys_c.last_used_at.is_(None), _api_keys_c.last_used_at < older_than)
            )
            .values(last_used_at=utcnow())
        )


# ---- usage ---------------------------------------------------------------------


_usage_events_c = usage_events.c


class UsageRepository(Repository):
    async def reserve(
        self,
        account_id: str,
        *,
        since: datetime,
        limit: int | None,
        doc_type: str,
        user_id: str | None,
        api_key_id: str | None,
    ) -> str | None:
        """Take one document of this period's allowance. None when the limit is reached."""
        async with self.database.engine.begin() as connection:
            await connection.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"usage:{account_id}"})
            if limit is not None:
                used = await connection.scalar(
                    select(func.count()).where(
                        _usage_events_c.account_id == account_id, _usage_events_c.created_at >= since
                    )
                )
                if used >= limit:
                    return None
            event_id = new_id("use")
            await connection.execute(
                insert(usage_events).values(
                    id=event_id,
                    account_id=account_id,
                    user_id=user_id,
                    api_key_id=api_key_id,
                    doc_type=doc_type,
                    created_at=utcnow(),
                )
            )
            return event_id

    async def confirm(self, event_id: str, *, extraction_id: str, pages: int) -> None:
        await self._run(
            update(usage_events).where(_usage_events_c.id == event_id).values(extraction_id=extraction_id, pages=pages)
        )

    async def release(self, event_id: str) -> None:
        await self._run(delete(usage_events).where(_usage_events_c.id == event_id))

    async def refund_extraction(self, account_id: str, extraction_id: str) -> None:
        """A failed extraction that is replaced by a fresh upload does not count twice."""
        await self._run(
            delete(usage_events).where(
                _usage_events_c.account_id == account_id, _usage_events_c.extraction_id == extraction_id
            )
        )

    async def totals(self, account_id: str, *, since: datetime) -> Document:
        row = await self._one(
            select(
                func.count().label("documents"), func.coalesce(func.sum(_usage_events_c.pages), 0).label("pages")
            ).where(_usage_events_c.account_id == account_id, _usage_events_c.created_at >= since)
        )
        return row or {"documents": 0, "pages": 0}


# ---- owned extraction ----------------------------------------------------------


_owned_extractions_c = owned_extractions.c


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
        return await self._one(
            select(owned_extractions).where(
                _owned_extractions_c.id == extraction_id, _owned_extractions_c.account_id == account_id
            )
        )

    async def find_by_hash(self, account_id: str, doc_type: str, sha256: str) -> Document | None:
        return await self._one(
            select(owned_extractions).where(
                _owned_extractions_c.account_id == account_id,
                _owned_extractions_c.doc_type == doc_type,
                _owned_extractions_c.sha256 == sha256,
            )
        )

    async def list(
        self, account_id: str, *, limit: int, before_id: str | None = None, doc_type: str | None = None
    ) -> list[Document]:
        query = select(owned_extractions).where(_owned_extractions_c.account_id == account_id)
        if before_id:
            query = query.where(_owned_extractions_c.id < before_id)
        if doc_type:
            query = query.where(_owned_extractions_c.doc_type == doc_type)
        return await self._all(query.order_by(_owned_extractions_c.id.desc()).limit(limit))

    async def delete(self, account_id: str, extraction_id: str) -> bool:
        statement = delete(owned_extractions).where(
            _owned_extractions_c.id == extraction_id, _owned_extractions_c.account_id == account_id
        )
        return await self._run(statement) == 1


# ---- billing event -------------------------------------------------------------


class BillingEventRepository(Repository):
    async def claim(self, event_id: str, *, event: str, subscription_id: str | None) -> bool:
        """True the first time an event id is seen; False for a repeat delivery."""
        statement = (
            pg_insert(billing_events)
            .values(id=event_id, event=event, subscription_id=subscription_id, created_at=utcnow())
            .on_conflict_do_nothing(index_elements=["id"])
        )
        return await self._run(statement) == 1
