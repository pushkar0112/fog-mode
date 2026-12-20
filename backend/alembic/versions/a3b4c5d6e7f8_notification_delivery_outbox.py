"""add durable notification delivery outbox

Revision ID: a3b4c5d6e7f8
Revises: f2a3b4c5d6e7
Create Date: 2026-12-18 19:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "a3b4c5d6e7f8"
down_revision = "f2a3b4c5d6e7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notification_delivery_outbox",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("notification_id", sa.Uuid(), nullable=False),
        sa.Column("channel", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("claim_token", sa.String(length=64), nullable=True),
        sa.Column("claim_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sns_message_id", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["notification_id"],
            ["notifications.id"],
            name="fk_notification_delivery_outbox_notification_id_notifications",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_notification_delivery_outbox"),
        sa.UniqueConstraint(
            "notification_id", name="uq_notification_delivery_outbox_notification_id"
        ),
        sa.CheckConstraint(
            "status IN ('pending','processing','delivered','failed')",
            name="ck_notification_delivery_outbox_valid_delivery_status",
        ),
        sa.CheckConstraint(
            "attempt_count >= 0",
            name="ck_notification_delivery_outbox_attempt_count_non_negative",
        ),
    )
    op.create_index(
        "ix_notification_delivery_outbox_status_created",
        "notification_delivery_outbox",
        ["status", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_notification_delivery_outbox_status_claim_expires",
        "notification_delivery_outbox",
        ["status", "claim_expires_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_notification_delivery_outbox_status_claim_expires",
        table_name="notification_delivery_outbox",
    )
    op.drop_index(
        "ix_notification_delivery_outbox_status_created",
        table_name="notification_delivery_outbox",
    )
    op.drop_table("notification_delivery_outbox")
