"""add rate_hits so rate limits hold across processes

Revision ID: 5d2a8c1e9f47
Revises: 3e9b5a7c1d24
Create Date: 2026-12-31 11:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5d2a8c1e9f47"
down_revision: str | None = "3e9b5a7c1d24"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PERSISTENT = "persistent"


def upgrade() -> None:
    op.create_table(
        "rate_hits",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("bucket", sa.String(length=64), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rate_hits")),
        schema=PERSISTENT,
    )
    op.create_index(
        "ix_rate_hits_bucket_at",
        "rate_hits",
        ["bucket", "at"],
        unique=False,
        schema=PERSISTENT,
    )


def downgrade() -> None:
    op.drop_index("ix_rate_hits_bucket_at", table_name="rate_hits", schema=PERSISTENT)
    op.drop_table("rate_hits", schema=PERSISTENT)
