"""add answer claim ids

Revision ID: 9d4b7e2c1a60
Revises: e5b1d7a3c902
Create Date: 2026-12-26 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "9d4b7e2c1a60"
down_revision: str | None = "e5b1d7a3c902"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Nullable: runs stored before this migration have no record of which claims
    # became sentences, so their answer carries no sentence anchors.
    op.add_column(
        "investigations",
        sa.Column(
            "answer_claim_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        schema="session",
    )


def downgrade() -> None:
    op.drop_column("investigations", "answer_claim_ids", schema="session")
