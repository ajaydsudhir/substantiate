"""add review snapshot

Revision ID: 5c8e2f1a9d37
Revises: 9d4b7e2c1a60
Create Date: 2026-12-27 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "5c8e2f1a9d37"
down_revision: str | None = "4c7e2a9f1d05"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Nullable: only a run paused for review has a snapshot, and finished runs clear it.
    op.add_column(
        "investigations",
        sa.Column(
            "review_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        schema="session",
    )


def downgrade() -> None:
    op.drop_column("investigations", "review_snapshot", schema="session")
