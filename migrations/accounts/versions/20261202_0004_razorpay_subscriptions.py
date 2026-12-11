"""Razorpay subscriptions on accounts, and applied webhook events

Revision ID: 7b1d0e4c9a52
Revises: 66c508762196
Create Date: 2026-12-02 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7b1d0e4c9a52"
down_revision: str | None = "66c508762196"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("accounts", sa.Column("subscription_id", sa.String(length=40), nullable=True))
    op.add_column("accounts", sa.Column("subscription_plan", sa.String(length=32), nullable=True))
    op.add_column("accounts", sa.Column("subscription_status", sa.String(length=24), nullable=True))
    op.add_column("accounts", sa.Column("subscription_current_end", sa.DateTime(timezone=True), nullable=True))
    op.create_unique_constraint(op.f("uq_accounts_subscription_id"), "accounts", ["subscription_id"])
    op.create_table(
        "billing_events",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("event", sa.String(length=64), nullable=False),
        sa.Column("subscription_id", sa.String(length=40), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_billing_events")),
    )


def downgrade() -> None:
    op.drop_table("billing_events")
    op.drop_constraint(op.f("uq_accounts_subscription_id"), "accounts", type_="unique")
    for column in ("subscription_current_end", "subscription_status", "subscription_plan", "subscription_id"):
        op.drop_column("accounts", column)
