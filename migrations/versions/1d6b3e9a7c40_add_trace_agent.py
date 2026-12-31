"""add the agent that made each trace event

Revision ID: 1d6b3e9a7c40
Revises: 6e1a9c3d7b52
Create Date: 2026-12-31 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "1d6b3e9a7c40"
down_revision: str | None = "6e1a9c3d7b52"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Nullable: events recorded before agents were named have no agent.
    op.add_column(
        "trace_events",
        sa.Column("agent", sa.Text(), nullable=True),
        schema="session",
    )


def downgrade() -> None:
    op.drop_column("trace_events", "agent", schema="session")
