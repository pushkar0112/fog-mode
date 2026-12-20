"""add booked class, coach, berth and boarding confirmation to journey legs

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-12-19 19:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "f6a7b8c9d0e1"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("journey_legs", sa.Column("booking_class", sa.String(length=8), nullable=True))
    op.add_column("journey_legs", sa.Column("booking_coach", sa.String(length=8), nullable=True))
    op.add_column("journey_legs", sa.Column("booking_seat", sa.Integer(), nullable=True))
    op.add_column(
        "journey_legs", sa.Column("booking_reference", sa.String(length=40), nullable=True)
    )
    op.add_column(
        "journey_legs",
        sa.Column("boarding_confirmed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_journey_legs_valid_booking_class"),
        "journey_legs",
        "booking_class IS NULL OR booking_class IN ('3A')",
    )
    op.create_check_constraint(
        op.f("ck_journey_legs_valid_booking_seat_range"),
        "journey_legs",
        "booking_seat IS NULL OR (booking_seat >= 1 AND booking_seat <= 64)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_journey_legs_valid_booking_seat_range"), "journey_legs", type_="check")
    op.drop_constraint(op.f("ck_journey_legs_valid_booking_class"), "journey_legs", type_="check")
    op.drop_column("journey_legs", "boarding_confirmed_at")
    op.drop_column("journey_legs", "booking_reference")
    op.drop_column("journey_legs", "booking_seat")
    op.drop_column("journey_legs", "booking_coach")
    op.drop_column("journey_legs", "booking_class")
