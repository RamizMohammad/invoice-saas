"""Dedupe per upload

Revision ID: 4572a09a5b5a
Revises: 00ab71ac146c
Create Date: 2026-11-28 15:42:27.799758
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "4572a09a5b5a"
down_revision: str | None = "00ab71ac146c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("deduplicated", sa.Boolean(), server_default=sa.text("true"), nullable=False))
    # Only deduplicated uploads compete for "one live copy per file".
    op.drop_index("uq_documents_type_sha_active", table_name="documents")
    op.create_index(
        "uq_documents_type_sha_active",
        "documents",
        ["doc_type", "sha256"],
        unique=True,
        postgresql_where=sa.text("active AND deduplicated"),
    )


def downgrade() -> None:
    op.drop_index("uq_documents_type_sha_active", table_name="documents")
    op.create_index(
        "uq_documents_type_sha_active",
        "documents",
        ["doc_type", "sha256"],
        unique=True,
        postgresql_where=sa.text("active"),
    )
    op.drop_column("documents", "deduplicated")
