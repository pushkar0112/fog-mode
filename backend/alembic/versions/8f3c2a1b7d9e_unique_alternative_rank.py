"""unique alternative rank per analysis

Revision ID: 8f3c2a1b7d9e
Revises: 6c78aadcadac
Create Date: 2026-12-16 13:00:00.000000
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op


revision: str = "8f3c2a1b7d9e"
down_revision: Union[str, None] = "6c78aadcadac"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index("ix_alternatives_analysis_rank", table_name="alternative_recommendations")
    op.create_index(
        "ix_alternatives_analysis_rank",
        "alternative_recommendations",
        ["analysis_id", "rank"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_alternatives_analysis_rank", table_name="alternative_recommendations")
    op.create_index(
        "ix_alternatives_analysis_rank",
        "alternative_recommendations",
        ["analysis_id", "rank"],
        unique=False,
    )
