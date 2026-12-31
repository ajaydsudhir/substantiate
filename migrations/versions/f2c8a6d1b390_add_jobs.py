"""add job table for queued investigation runs

Revision ID: f2c8a6d1b390
Revises: b7e4a1d9c035
Create Date: 2026-12-31 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f2c8a6d1b390"
down_revision: str | None = "b7e4a1d9c035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SESSION = "session"


def upgrade() -> None:
    op.create_table(
        "jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("investigation_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("lease_owner", sa.Text(), nullable=True),
        sa.Column("lease_token", sa.Uuid(), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "state IN ('queued', 'running', 'done', 'failed')",
            name=op.f("ck_jobs_state_known"),
        ),
        sa.ForeignKeyConstraint(
            ["investigation_id"],
            [f"{SESSION}.investigations.id"],
            name=op.f("fk_jobs_investigation_id_investigations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jobs")),
        sa.UniqueConstraint("investigation_id", name=op.f("uq_jobs_investigation_id")),
        schema=SESSION,
    )
    op.create_index(
        "ix_jobs_state_created",
        "jobs",
        ["state", "created_at"],
        unique=False,
        schema=SESSION,
    )


def downgrade() -> None:
    op.drop_index("ix_jobs_state_created", table_name="jobs", schema=SESSION)
    op.drop_table("jobs", schema=SESSION)
