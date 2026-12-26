"""add answer confidence

Revision ID: 4c7e2a9f1d05
Revises: 9d4b7e2c1a60
Create Date: 2026-12-26 13:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "4c7e2a9f1d05"
down_revision: str | None = "9d4b7e2c1a60"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Nullable: runs stored before this migration have no confidence rule result.
    op.add_column(
        "investigations",
        sa.Column("answer_confidence", sa.Text(), nullable=True),
        schema="session",
    )


def downgrade() -> None:
    op.drop_column("investigations", "answer_confidence", schema="session")
