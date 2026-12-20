"""add monitoring scheduler state table

Revision ID: c8d9e1f2a3b4
Revises: b7c2e4f1a8d3
Create Date: 2026-12-17 17:30:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "c8d9e1f2a3b4"
down_revision = "b7c2e4f1a8d3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "monitoring_scheduler_state",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("is_running", sa.Boolean(), nullable=False),
        sa.Column("worker_id", sa.String(length=64), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_cycle_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_cycle_completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_cycle_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_eligible_count", sa.Integer(), nullable=False),
        sa.Column("last_checked_count", sa.Integer(), nullable=False),
        sa.Column("last_skipped_count", sa.Integer(), nullable=False),
        sa.Column("last_stopped_quota", sa.Boolean(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_monitoring_scheduler_state"),
    )


def downgrade() -> None:
    op.drop_table("monitoring_scheduler_state")
