"""add shared railradar cache table

Revision ID: d9e0f2a3b4c5
Revises: c8d9e1f2a3b4
Create Date: 2026-12-17 17:50:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "d9e0f2a3b4c5"
down_revision = "c8d9e1f2a3b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "railradar_cache_entries",
        sa.Column("cache_key", sa.String(length=160), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("cached_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("cache_key", name="pk_railradar_cache_entries"),
    )
    op.create_index(
        "ix_railradar_cache_entries_expires_at",
        "railradar_cache_entries",
        ["expires_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_railradar_cache_entries_expires_at", table_name="railradar_cache_entries")
    op.drop_table("railradar_cache_entries")
