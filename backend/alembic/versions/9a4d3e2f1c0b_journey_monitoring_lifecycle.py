"""add journey monitoring lifecycle columns

Revision ID: 9a4d3e2f1c0b
Revises: 8f3c2a1b7d9e
Create Date: 2026-12-17 13:15:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "9a4d3e2f1c0b"
down_revision = "8f3c2a1b7d9e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "journeys",
        sa.Column(
            "monitoring_state",
            sa.String(length=20),
            nullable=False,
            server_default="not_monitored",
        ),
    )
    op.add_column(
        "journeys",
        sa.Column("last_monitored_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        "ck_journeys_valid_monitoring_state",
        "journeys",
        "monitoring_state IN ('not_monitored','active','paused','completed','disrupted')",
    )
    op.create_index(
        "ix_journeys_monitoring_state",
        "journeys",
        ["status", "monitoring_state"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_journeys_monitoring_state", table_name="journeys")
    op.drop_constraint("ck_journeys_valid_monitoring_state", "journeys", type_="check")
    op.drop_column("journeys", "last_monitored_at")
    op.drop_column("journeys", "monitoring_state")
