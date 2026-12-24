"""add daily spend ledger

Revision ID: c4a8e2f1b907
Revises: 7f2d4c9e1a83
Create Date: 2026-12-24 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4a8e2f1b907"
down_revision: str | None = "7f2d4c9e1a83"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The ledger lives outside the session schema, so purging a session cannot lower
    # the day's committed total. It starts empty: runs made before this migration are
    # not added to it.
    op.create_table(
        "daily_spend",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column(
            "committed_usd",
            sa.Numeric(12, 6),
            server_default="0",
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("day", name=op.f("pk_daily_spend")),
        schema="persistent",
    )


def downgrade() -> None:
    op.drop_table("daily_spend", schema="persistent")
