"""add investigation live activity

Revision ID: 9c4f1e7a2b35
Revises: 7d2e9b4c1a60
Create Date: 2027-01-01 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "9c4f1e7a2b35"
down_revision: str | None = "7d2e9b4c1a60"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SESSION = "session"


def upgrade() -> None:
    op.add_column(
        "investigations",
        sa.Column("activity", postgresql.JSONB(), nullable=True),
        schema=SESSION,
    )


def downgrade() -> None:
    op.drop_column("investigations", "activity", schema=SESSION)
