"""add session uploads

Revision ID: 7a1f3c9e2b48
Revises: 5c8e2f1a9d37
Create Date: 2026-12-30 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7a1f3c9e2b48"
down_revision: str | None = "5c8e2f1a9d37"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # One row per (session, content hash). Purge at close removes a session's rows.
    op.create_table(
        "session_uploads",
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("session_id", "sha256"),
        schema="session",
    )
    op.create_index(
        op.f("ix_session_session_uploads_session_id"),
        "session_uploads",
        ["session_id"],
        unique=False,
        schema="session",
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_session_session_uploads_session_id"),
        table_name="session_uploads",
        schema="session",
    )
    op.drop_table("session_uploads", schema="session")
