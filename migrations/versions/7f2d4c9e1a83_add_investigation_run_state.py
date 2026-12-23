"""add investigation run state

Revision ID: 7f2d4c9e1a83
Revises: 3c1e9a7b5d20
Create Date: 2026-12-23 12:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "7f2d4c9e1a83"
down_revision: str | None = "3c1e9a7b5d20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "investigations", sa.Column("stage", sa.Text(), nullable=True), schema="session"
    )
    op.add_column(
        "investigations",
        sa.Column("steps", sa.Integer(), server_default="0", nullable=False),
        schema="session",
    )
    op.add_column(
        "investigations",
        sa.Column("answer", sa.Text(), nullable=True),
        schema="session",
    )
    op.add_column(
        "investigations",
        sa.Column("answer_status", sa.Text(), nullable=True),
        schema="session",
    )
    op.add_column(
        "investigations",
        sa.Column("gaps", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        schema="session",
    )
    op.add_column(
        "investigations",
        sa.Column("spent_usd", sa.Numeric(12, 6), nullable=True),
        schema="session",
    )
    op.add_column(
        "investigations",
        sa.Column("failure", sa.Text(), nullable=True),
        schema="session",
    )


def downgrade() -> None:
    for column in ("failure", "spent_usd", "gaps", "answer_status", "answer", "steps"):
        op.drop_column("investigations", column, schema="session")
    op.drop_column("investigations", "stage", schema="session")
