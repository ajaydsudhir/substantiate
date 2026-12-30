"""add span to evidence relationships

Revision ID: b7e4a1d9c035
Revises: a3d9f0c6e1b4
Create Date: 2026-12-30 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b7e4a1d9c035"
down_revision: str | None = "a3d9f0c6e1b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SESSION = "session"


def upgrade() -> None:
    # Old verdicts have no span: they were judged on the whole passage.
    op.add_column(
        "evidence_relationships",
        sa.Column("span", postgresql.JSONB(), nullable=True),
        schema=SESSION,
    )
    op.add_column(
        "evidence_relationships",
        sa.Column("span_kind", sa.Text(), nullable=True),
        schema=SESSION,
    )


def downgrade() -> None:
    op.drop_column("evidence_relationships", "span_kind", schema=SESSION)
    op.drop_column("evidence_relationships", "span", schema=SESSION)
