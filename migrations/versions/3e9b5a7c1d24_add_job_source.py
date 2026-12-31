"""add source to jobs so a worker runs the same scope the API asked for

Revision ID: 3e9b5a7c1d24
Revises: f2c8a6d1b390
Create Date: 2026-12-31 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3e9b5a7c1d24"
down_revision: str | None = "f2c8a6d1b390"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SESSION = "session"


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column("source", sa.Text(), server_default="all", nullable=False),
        schema=SESSION,
    )


def downgrade() -> None:
    op.drop_column("jobs", "source", schema=SESSION)
