"""Read models for the evidence view: one evidence row with its source and tier.

Read-only. Nothing here writes, and the caller owns the transaction.
"""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from substantiate.domain.evidence import Evidence
from substantiate.storage.orm import EvidenceRow, SourceRow
from substantiate.storage.repositories import evidence_from_row


@dataclass(frozen=True)
class SourceView:
    id: UUID
    origin: str
    source_type: str
    publisher: str | None
    published_on: date | None
    credibility_tier: str | None
    credibility_rationale: str | None


@dataclass(frozen=True)
class EvidenceView:
    evidence: Evidence
    source: SourceView


def evidence_view(db: Session, evidence_id: UUID) -> EvidenceView | None:
    row = db.execute(
        select(EvidenceRow, SourceRow)
        .join(SourceRow, SourceRow.id == EvidenceRow.source_id)
        .where(EvidenceRow.id == evidence_id)
    ).first()
    if row is None:
        return None
    evidence_row, source_row = row
    return EvidenceView(
        evidence=evidence_from_row(evidence_row),
        source=SourceView(
            id=source_row.id,
            origin=source_row.origin,
            source_type=source_row.source_type,
            publisher=source_row.publisher,
            published_on=source_row.published_on,
            credibility_tier=source_row.credibility_tier,
            credibility_rationale=source_row.credibility_rationale,
        ),
    )
