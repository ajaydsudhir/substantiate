"""add occurrence spans and source snapshot hash

Revision ID: a3d9f0c6e1b4
Revises: 7a1f3c9e2b48
Create Date: 2026-12-30 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "a3d9f0c6e1b4"
down_revision: str | None = "7a1f3c9e2b48"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PERSISTENT = "persistent"


def upgrade() -> None:
    # A span is per place: identical text in two places is one evidence row but two
    # occurrences, and each citation needs its own place's span.
    op.add_column(
        "evidence_occurrences",
        sa.Column("span", JSONB(), nullable=True),
        schema=PERSISTENT,
    )
    op.add_column(
        "evidence_occurrences",
        sa.Column("span_kind", sa.Text(), nullable=True),
        schema=PERSISTENT,
    )
    op.add_column(
        "sources",
        sa.Column("snapshot_sha256", sa.String(length=64), nullable=True),
        schema=PERSISTENT,
    )
    # Back-fill: a place with a page and a box becomes a page_bbox span. Places without
    # a box get no span, because a span must not be invented from a page alone.
    op.execute(
        """
        UPDATE persistent.evidence_occurrences
        SET span = jsonb_build_object(
                'kind', 'page_bbox',
                'page', (location->>'page')::int,
                'bbox', bbox),
            span_kind = 'page_bbox'
        WHERE bbox IS NOT NULL AND location->>'page' IS NOT NULL
        """
    )


def downgrade() -> None:
    op.drop_column("sources", "snapshot_sha256", schema=PERSISTENT)
    op.drop_column("evidence_occurrences", "span_kind", schema=PERSISTENT)
    op.drop_column("evidence_occurrences", "span", schema=PERSISTENT)
