"""add LangGraph checkpoints so a restarted run resumes at its last finished node

Revision ID: 9c4e1b7a2d63
Revises: 5d2a8c1e9f47
Create Date: 2026-12-31 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9c4e1b7a2d63"
down_revision: str | None = "5d2a8c1e9f47"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SESSION = "session"


def upgrade() -> None:
    op.create_table(
        "checkpoints",
        sa.Column("investigation_id", sa.Uuid(), nullable=False),
        sa.Column("checkpoint_ns", sa.Text(), nullable=False),
        sa.Column("checkpoint_id", sa.Text(), nullable=False),
        sa.Column("parent_id", sa.Text(), nullable=True),
        sa.Column("value_type", sa.Text(), nullable=False),
        sa.Column("value", sa.LargeBinary(), nullable=False),
        sa.Column("metadata_type", sa.Text(), nullable=False),
        sa.Column("metadata", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["investigation_id"],
            [f"{SESSION}.investigations.id"],
            name=op.f("fk_checkpoints_investigation_id_investigations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "investigation_id",
            "checkpoint_ns",
            "checkpoint_id",
            name=op.f("pk_checkpoints"),
        ),
        schema=SESSION,
    )
    op.create_table(
        "checkpoint_writes",
        sa.Column("investigation_id", sa.Uuid(), nullable=False),
        sa.Column("checkpoint_ns", sa.Text(), nullable=False),
        sa.Column("checkpoint_id", sa.Text(), nullable=False),
        sa.Column("task_id", sa.Text(), nullable=False),
        sa.Column("idx", sa.Integer(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("value_type", sa.Text(), nullable=False),
        sa.Column("value", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(
            ["investigation_id"],
            [f"{SESSION}.investigations.id"],
            name=op.f("fk_checkpoint_writes_investigation_id_investigations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "investigation_id",
            "checkpoint_ns",
            "checkpoint_id",
            "task_id",
            "idx",
            name=op.f("pk_checkpoint_writes"),
        ),
        schema=SESSION,
    )


def downgrade() -> None:
    op.drop_table("checkpoint_writes", schema=SESSION)
    op.drop_table("checkpoints", schema=SESSION)
