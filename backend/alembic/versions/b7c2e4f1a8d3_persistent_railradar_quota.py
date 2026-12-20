"""add persistent railradar quota tables

Revision ID: b7c2e4f1a8d3
Revises: 9a4d3e2f1c0b
Create Date: 2026-12-17 17:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "b7c2e4f1a8d3"
down_revision = "9a4d3e2f1c0b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "railradar_quota_months",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("monthly_limit", sa.Integer(), nullable=False),
        sa.Column("requests_used", sa.Integer(), nullable=False),
        sa.Column("schedule_requests", sa.Integer(), nullable=False),
        sa.Column("live_requests", sa.Integer(), nullable=False),
        sa.Column("other_requests", sa.Integer(), nullable=False),
        sa.Column("failed_requests", sa.Integer(), nullable=False),
        sa.Column("header_monthly_limit", sa.Integer(), nullable=True),
        sa.Column("header_monthly_remaining", sa.Integer(), nullable=True),
        sa.Column("last_request_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "month >= 1 AND month <= 12", name="ck_railradar_quota_months_valid_month"
        ),
        sa.CheckConstraint(
            "requests_used >= 0", name="ck_railradar_quota_months_requests_used_non_negative"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_railradar_quota_months"),
        sa.UniqueConstraint("year", "month", name="uq_railradar_quota_months_year_month"),
    )
    op.create_table(
        "railradar_request_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("quota_month_id", sa.Uuid(), nullable=False),
        sa.Column("category", sa.String(length=20), nullable=False),
        sa.Column("endpoint", sa.String(length=255), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=True),
        sa.Column("succeeded", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "category IN ('schedule','live','lookup','other')",
            name="ck_railradar_request_logs_valid_category",
        ),
        sa.ForeignKeyConstraint(
            ["quota_month_id"],
            ["railradar_quota_months.id"],
            name="fk_railradar_request_logs_quota_month_id_railradar_quota_months",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_railradar_request_logs"),
    )
    op.create_index(
        "ix_railradar_request_logs_quota_month_id",
        "railradar_request_logs",
        ["quota_month_id"],
        unique=False,
    )
    op.create_index(
        "ix_railradar_request_logs_created_at",
        "railradar_request_logs",
        ["created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_railradar_request_logs_created_at", table_name="railradar_request_logs")
    op.drop_index("ix_railradar_request_logs_quota_month_id", table_name="railradar_request_logs")
    op.drop_table("railradar_request_logs")
    op.drop_table("railradar_quota_months")
