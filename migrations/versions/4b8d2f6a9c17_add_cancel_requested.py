"""add investigations.cancel_requested: a person can stop a running investigation

Revision ID: 4b8d2f6a9c17
Revises: a7f3d2c9e104
Create Date: 2026-12-31 14:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "4b8d2f6a9c17"
down_revision: str | None = "a7f3d2c9e104"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SESSION = "session"


def upgrade() -> None:
    op.add_column(
        "investigations",
        sa.Column(
            "cancel_requested",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        schema=SESSION,
    )


def downgrade() -> None:
    op.drop_column("investigations", "cancel_requested", schema=SESSION)
