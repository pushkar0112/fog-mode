"""add rescue mode replans and personalised alternative fields

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-19 17:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "alternative_recommendations",
        sa.Column("walking_requirement_minutes", sa.Float(), nullable=True),
    )
    op.add_column(
        "alternative_recommendations",
        sa.Column("boarding_allowance_minutes", sa.Float(), nullable=True),
    )
    op.add_column(
        "alternative_recommendations",
        sa.Column("safety_buffer_minutes", sa.Float(), nullable=True),
    )
    op.add_column(
        "alternative_recommendations",
        sa.Column("personalised_required_minutes", sa.Float(), nullable=True),
    )
    op.add_column(
        "alternative_recommendations",
        sa.Column("waiting_minutes", sa.Float(), nullable=True),
    )
    op.add_column(
        "alternative_recommendations",
        sa.Column(
            "data_basis",
            sa.String(length=24),
            nullable=False,
            server_default="timetable_only",
        ),
    )
    op.add_column(
        "alternative_recommendations",
        sa.Column(
            "additional_transfers",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.alter_column("alternative_recommendations", "data_basis", server_default=None)
    op.alter_column("alternative_recommendations", "additional_transfers", server_default=None)

    op.create_table(
        "journey_replans",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("journey_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=True),
        sa.Column("from_leg_id", sa.Uuid(), nullable=True),
        sa.Column("to_leg_id", sa.Uuid(), nullable=True),
        sa.Column("alternative_train_id", sa.Uuid(), nullable=False),
        sa.Column("from_station_id", sa.Uuid(), nullable=False),
        sa.Column("to_station_id", sa.Uuid(), nullable=False),
        sa.Column("service_date", sa.Date(), nullable=False),
        sa.Column("scheduled_departure", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scheduled_arrival", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("previous_onward", sa.JSON(), nullable=False),
        sa.Column("invalidated_booking", sa.JSON(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('confirmed')", name=op.f("ck_journey_replans_valid_replan_status")
        ),
        sa.ForeignKeyConstraint(
            ["alternative_train_id"],
            ["trains.id"],
            name=op.f("fk_journey_replans_alternative_train_id_trains"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["connection_analyses.id"],
            name=op.f("fk_journey_replans_analysis_id_connection_analyses"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["from_leg_id"],
            ["journey_legs.id"],
            name=op.f("fk_journey_replans_from_leg_id_journey_legs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["from_station_id"],
            ["stations.id"],
            name=op.f("fk_journey_replans_from_station_id_stations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["journey_id"],
            ["journeys.id"],
            name=op.f("fk_journey_replans_journey_id_journeys"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["to_leg_id"],
            ["journey_legs.id"],
            name=op.f("fk_journey_replans_to_leg_id_journey_legs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["to_station_id"],
            ["stations.id"],
            name=op.f("fk_journey_replans_to_station_id_stations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_journey_replans")),
    )
    op.create_index(
        op.f("ix_journey_replans_journey_id"), "journey_replans", ["journey_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_journey_replans_journey_id"), table_name="journey_replans")
    op.drop_table("journey_replans")
    op.drop_column("alternative_recommendations", "additional_transfers")
    op.drop_column("alternative_recommendations", "data_basis")
    op.drop_column("alternative_recommendations", "waiting_minutes")
    op.drop_column("alternative_recommendations", "personalised_required_minutes")
    op.drop_column("alternative_recommendations", "safety_buffer_minutes")
    op.drop_column("alternative_recommendations", "boarding_allowance_minutes")
    op.drop_column("alternative_recommendations", "walking_requirement_minutes")
