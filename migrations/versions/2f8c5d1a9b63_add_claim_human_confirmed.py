"""add the human-confirmed flag to claims

Revision ID: 2f8c5d1a9b63
Revises: 1d6b3e9a7c40
Create Date: 2026-12-31 13:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2f8c5d1a9b63"
down_revision: str | None = "1d6b3e9a7c40"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Existing claims were never confirmed by a person, so the default is false.
    op.add_column(
        "claims",
        sa.Column(
            "human_confirmed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        schema="session",
    )


def downgrade() -> None:
    op.drop_column("claims", "human_confirmed", schema="session")
