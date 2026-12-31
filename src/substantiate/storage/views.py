"""Read models for the evidence view: one evidence row with its source and tier.

Read-only. Nothing here writes, and the caller owns the transaction.
"""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.orm import Session

from substantiate.domain.evidence import Evidence
from substantiate.domain.spans import Span, TimeSpan
from substantiate.storage.orm import EvidenceOccurrenceRow, EvidenceRow, SourceRow
from substantiate.storage.repositories import evidence_from_row

_SPAN = TypeAdapter(Span)


@dataclass(frozen=True)
class SourceView:
    id: UUID
    origin: str
    source_type: str
    publisher: str | None
    published_on: date | None
    credibility_tier: str | None
    credibility_rationale: str | None
    snapshot_sha256: str | None = None
    # Set for an upload: the session that owns the copy.
    session_id: UUID | None = None


@dataclass(frozen=True)
class EvidenceView:
    evidence: Evidence
    source: SourceView
    # The span of the first place that has one, else the time range of a media segment.
    span: Span | None = None
    # None: a global passage. Set: an upload, visible only to this session.
    session_id: UUID | None = None


def evidence_view(db: Session, evidence_id: UUID) -> EvidenceView | None:
    row = db.execute(
        select(EvidenceRow, SourceRow)
        .join(SourceRow, SourceRow.id == EvidenceRow.source_id)
        .where(EvidenceRow.id == evidence_id)
    ).first()
    if row is None:
        return None
    evidence_row, source_row = row
    evidence = evidence_from_row(evidence_row)
    return EvidenceView(
        evidence=evidence,
        session_id=evidence_row.session_id,
        span=_span_of(db, evidence_id, evidence.location.time_range),
        source=SourceView(
            id=source_row.id,
            origin=source_row.origin,
            source_type=source_row.source_type,
            publisher=source_row.publisher,
            published_on=source_row.published_on,
            credibility_tier=source_row.credibility_tier,
            credibility_rationale=source_row.credibility_rationale,
            snapshot_sha256=source_row.snapshot_sha256,
            session_id=source_row.session_id,
        ),
    )


def _span_of(
    db: Session, evidence_id: UUID, time_range: tuple[float, float] | None
) -> Span | None:
    """The span stored with the first place, else a time span from the segment's time.
    A stored span that no longer validates is skipped, not served."""
    stored = db.scalars(
        select(EvidenceOccurrenceRow.span)
        .where(
            EvidenceOccurrenceRow.evidence_id == evidence_id,
            EvidenceOccurrenceRow.span.is_not(None),
        )
        .order_by(EvidenceOccurrenceRow.position)
    ).all()
    for payload in stored:
        try:
            return _SPAN.validate_python(payload)
        except ValueError:
            continue
    if time_range is not None:
        start, end = time_range
        if end > start >= 0:
            return TimeSpan(start=start, end=end)
    return None
