"""add call_cache: completed paid calls per investigation, so re-runs do not repay

Revision ID: a7f3d2c9e104
Revises: 9c4e1b7a2d63
Create Date: 2026-12-31 13:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a7f3d2c9e104"
down_revision: str | None = "9c4e1b7a2d63"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SESSION = "session"


def upgrade() -> None:
    op.create_table(
        "call_cache",
        sa.Column("investigation_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["investigation_id"],
            [f"{SESSION}.investigations.id"],
            name=op.f("fk_call_cache_investigation_id_investigations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("investigation_id", "key", name=op.f("pk_call_cache")),
        schema=SESSION,
    )


def downgrade() -> None:
    op.drop_table("call_cache", schema=SESSION)
