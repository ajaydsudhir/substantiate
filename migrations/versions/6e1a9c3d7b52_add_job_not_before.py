"""add jobs.not_before: a retried job waits before it is claimed again

Revision ID: 6e1a9c3d7b52
Revises: 4b8d2f6a9c17
Create Date: 2026-12-31 15:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "6e1a9c3d7b52"
down_revision: str | None = "4b8d2f6a9c17"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SESSION = "session"


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column("not_before", sa.DateTime(timezone=True), nullable=True),
        schema=SESSION,
    )


def downgrade() -> None:
    op.drop_column("jobs", "not_before", schema=SESSION)
