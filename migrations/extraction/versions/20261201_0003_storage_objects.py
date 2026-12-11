"""Storage objects: key -> PixelVault file_id

Revision ID: 7d3b2c1e9f04
Revises: 4572a09a5b5a
Create Date: 2026-12-01 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7d3b2c1e9f04"
down_revision: str | None = "4572a09a5b5a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "storage_objects",
        sa.Column("key", sa.String(length=512), nullable=False),
        sa.Column("file_id", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_storage_objects")),
    )


def downgrade() -> None:
    op.drop_table("storage_objects")
