"""add investigation options and finished_at

Revision ID: 7d2e9b4c1a60
Revises: 3a9e4c2b7d18
Create Date: 2027-01-01 07:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "7d2e9b4c1a60"
down_revision: str | None = "3a9e4c2b7d18"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SESSION = "session"


def upgrade() -> None:
    op.add_column(
        "investigations",
        sa.Column("options", postgresql.JSONB(), nullable=True),
        schema=SESSION,
    )
    op.add_column(
        "investigations",
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        schema=SESSION,
    )


def downgrade() -> None:
    op.drop_column("investigations", "finished_at", schema=SESSION)
    op.drop_column("investigations", "options", schema=SESSION)
