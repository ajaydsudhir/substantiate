"""scope sources and evidence to one session; NULL means global

Revision ID: 3a9e4c2b7d18
Revises: 2f8c5d1a9b63
Create Date: 2026-12-31 14:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3a9e4c2b7d18"
down_revision: str | None = "2f8c5d1a9b63"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Global rows (session_id NULL) share this sentinel in the unique indexes, so the
# existing global dedupe still holds. A session's uploads never match another scope.
_NO_SESSION = "'00000000-0000-0000-0000-000000000000'::uuid"


def upgrade() -> None:
    op.add_column(
        "sources",
        sa.Column("session_id", sa.Uuid(), nullable=True),
        schema="persistent",
    )
    op.add_column(
        "evidence",
        sa.Column("session_id", sa.Uuid(), nullable=True),
        schema="persistent",
    )
    op.create_index(
        "ix_persistent_sources_session_id",
        "sources",
        ["session_id"],
        schema="persistent",
    )
    op.create_index(
        "ix_persistent_evidence_session_id",
        "evidence",
        ["session_id"],
        schema="persistent",
    )
    op.execute("DROP INDEX persistent.uq_evidence_top_level_hash")
    op.execute("DROP INDEX persistent.uq_evidence_child_hash")
    op.execute(
        f"""
        CREATE UNIQUE INDEX uq_evidence_top_level_hash
        ON persistent.evidence (COALESCE(session_id, {_NO_SESSION}), content_hash)
        WHERE parent_element_id IS NULL
        """
    )
    op.execute(
        f"""
        CREATE UNIQUE INDEX uq_evidence_child_hash
        ON persistent.evidence (
            COALESCE(session_id, {_NO_SESSION}), parent_element_id, content_hash
        )
        WHERE parent_element_id IS NOT NULL
        """
    )


def downgrade() -> None:
    # Session rows would collide once the scope is dropped, so remove them first.
    op.execute(
        "DELETE FROM persistent.evidence_occurrences WHERE source_id IN "
        "(SELECT id FROM persistent.sources WHERE session_id IS NOT NULL)"
    )
    op.execute("DELETE FROM persistent.evidence WHERE session_id IS NOT NULL")
    op.execute("DELETE FROM persistent.sources WHERE session_id IS NOT NULL")
    op.execute("DROP INDEX persistent.uq_evidence_top_level_hash")
    op.execute("DROP INDEX persistent.uq_evidence_child_hash")
    op.create_index(
        "uq_evidence_top_level_hash",
        "evidence",
        ["content_hash"],
        unique=True,
        schema="persistent",
        postgresql_where=sa.text("parent_element_id IS NULL"),
    )
    op.create_index(
        "uq_evidence_child_hash",
        "evidence",
        ["parent_element_id", "content_hash"],
        unique=True,
        schema="persistent",
        postgresql_where=sa.text("parent_element_id IS NOT NULL"),
    )
    op.drop_index(
        "ix_persistent_evidence_session_id", table_name="evidence", schema="persistent"
    )
    op.drop_index(
        "ix_persistent_sources_session_id", table_name="sources", schema="persistent"
    )
    op.drop_column("evidence", "session_id", schema="persistent")
    op.drop_column("sources", "session_id", schema="persistent")
