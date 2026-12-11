"""Extraction ownership

Revision ID: e25a6d2eca49
Revises: 54e1299df91b
Create Date: 2026-11-28 15:44:31.451166
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e25a6d2eca49"
down_revision: str | None = "54e1299df91b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "extractions",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("account_id", sa.String(length=40), nullable=False),
        sa.Column("uploaded_by", sa.String(length=40), nullable=True),
        sa.Column("doc_type", sa.String(length=64), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name=op.f("fk_extractions_account_id_accounts"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by"], ["users.id"], name=op.f("fk_extractions_uploaded_by_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_extractions")),
    )
    op.create_index(
        "ix_extractions_account_list", "extractions", ["account_id", sa.literal_column("id DESC")], unique=False
    )
    op.create_index("uq_extractions_account_file", "extractions", ["account_id", "doc_type", "sha256"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_extractions_account_file", table_name="extractions")
    op.drop_index("ix_extractions_account_list", table_name="extractions")
    op.drop_table("extractions")
