"""The accounts app's tables, on their own metadata (migrations/accounts)."""

from __future__ import annotations

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, MetaData, String, Table, text

from src.db.metadata import NAMING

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
