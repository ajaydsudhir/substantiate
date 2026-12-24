"""scope evidence hash uniqueness and occurrence key by position

Revision ID: e5b1d7a3c902
Revises: c4a8e2f1b907
Create Date: 2026-12-24 13:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5b1d7a3c902"
down_revision: str | None = "c4a8e2f1b907"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PERSISTENT = "persistent"


def upgrade() -> None:
    # Identical figure descriptions used to share one row, so a figure whose text
    # matched another figure's never got its own description and paid again.
    op.drop_constraint(
        "uq_evidence_content_hash", "evidence", schema=PERSISTENT, type_="unique"
    )
    op.create_index(
        "uq_evidence_top_level_hash",
        "evidence",
        ["content_hash"],
        unique=True,
        schema=PERSISTENT,
        postgresql_where=sa.text("parent_element_id IS NULL"),
    )
    op.create_index(
        "uq_evidence_child_hash",
        "evidence",
        ["parent_element_id", "content_hash"],
        unique=True,
        schema=PERSISTENT,
        postgresql_where=sa.text("parent_element_id IS NOT NULL"),
    )
    # The same text at two places on one page is two occurrences. Existing rows get
    # position 0: each (evidence, source, location) had one row before this change.
    op.add_column(
        "evidence_occurrences",
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        schema=PERSISTENT,
    )
    op.drop_constraint(
        "uq_occurrence_place", "evidence_occurrences", schema=PERSISTENT, type_="unique"
    )
    op.create_unique_constraint(
        "uq_occurrence_place",
        "evidence_occurrences",
        ["evidence_id", "source_id", "location", "position"],
        schema=PERSISTENT,
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_occurrence_place", "evidence_occurrences", schema=PERSISTENT, type_="unique"
    )
    op.create_unique_constraint(
        "uq_occurrence_place",
        "evidence_occurrences",
        ["evidence_id", "source_id", "location"],
        schema=PERSISTENT,
    )
    op.drop_column("evidence_occurrences", "position", schema=PERSISTENT)
    op.drop_index("uq_evidence_child_hash", table_name="evidence", schema=PERSISTENT)
    op.drop_index(
        "uq_evidence_top_level_hash", table_name="evidence", schema=PERSISTENT
    )
    op.create_unique_constraint(
        "uq_evidence_content_hash",
        "evidence",
        ["content_hash"],
        schema=PERSISTENT,
    )
