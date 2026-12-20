"""add personalised transfer profiles

Revision ID: d4e5f6a7b8c9
Revises: b4c5d6e7f8a9
Create Date: 2026-12-19 15:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "d4e5f6a7b8c9"
down_revision = "b4c5d6e7f8a9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "transfer_profiles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("profile_type", sa.String(length=32), nullable=False),
        sa.Column("walking_minutes", sa.Integer(), nullable=True),
        sa.Column("boarding_allowance_minutes", sa.Integer(), nullable=True),
        sa.Column("safety_buffer_minutes", sa.Integer(), nullable=True),
        sa.Column("has_children", sa.Boolean(), nullable=False),
        sa.Column("travelling_with_elderly", sa.Boolean(), nullable=False),
        sa.Column("heavy_luggage", sa.Boolean(), nullable=False),
        sa.Column("reduced_mobility", sa.Boolean(), nullable=False),
        sa.Column("wheelchair_assistance", sa.Boolean(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "profile_type IN ('individual','family_with_children','elderly_companion',"
            "'heavy_luggage','reduced_mobility','wheelchair_assistance','custom')",
            name=op.f("ck_transfer_profiles_valid_profile_type"),
        ),
        sa.CheckConstraint(
            "walking_minutes IS NULL OR (walking_minutes >= 0 AND walking_minutes <= 180)",
            name=op.f("ck_transfer_profiles_walking_minutes_range"),
        ),
        sa.CheckConstraint(
            "boarding_allowance_minutes IS NULL OR "
            "(boarding_allowance_minutes >= 0 AND boarding_allowance_minutes <= 60)",
            name=op.f("ck_transfer_profiles_boarding_allowance_range"),
        ),
        sa.CheckConstraint(
            "safety_buffer_minutes IS NULL OR "
            "(safety_buffer_minutes >= 0 AND safety_buffer_minutes <= 60)",
            name=op.f("ck_transfer_profiles_profile_safety_buffer_range"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_transfer_profiles_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transfer_profiles")),
    )
    op.create_index(
        op.f("ix_transfer_profiles_user_id"), "transfer_profiles", ["user_id"], unique=False
    )
    op.create_index(
        "uq_transfer_profiles_user_default",
        "transfer_profiles",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("is_default"),
    )
    op.add_column("journeys", sa.Column("transfer_profile_id", sa.Uuid(), nullable=True))
    op.create_index(
        op.f("ix_journeys_transfer_profile_id"),
        "journeys",
        ["transfer_profile_id"],
        unique=False,
    )
    op.create_foreign_key(
        op.f("fk_journeys_transfer_profile_id_transfer_profiles"),
        "journeys",
        "transfer_profiles",
        ["transfer_profile_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_journeys_transfer_profile_id_transfer_profiles"),
        "journeys",
        type_="foreignkey",
    )
    op.drop_index(op.f("ix_journeys_transfer_profile_id"), table_name="journeys")
    op.drop_column("journeys", "transfer_profile_id")
    op.drop_index("uq_transfer_profiles_user_default", table_name="transfer_profiles")
    op.drop_index(op.f("ix_transfer_profiles_user_id"), table_name="transfer_profiles")
    op.drop_table("transfer_profiles")
