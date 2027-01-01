"""Repositories convert between domain models and rows. They never commit:
the caller owns the transaction."""

from collections.abc import Sequence
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from substantiate.domain.evidence import BoundingBox, Evidence, Location, Source
from substantiate.domain.independence import lineage_key
from substantiate.domain.spans import Span
from substantiate.domain.tiering import assign_tier
from substantiate.storage.orm import (
    EMBEDDING_DIMENSION,
    EvidenceOccurrenceRow,
    EvidenceRow,
    SourceRow,
)


def _source_from_row(row: SourceRow) -> Source:
    return Source.model_validate(
        {
            "id": row.id,
            "source_type": row.source_type,
            "origin": row.origin,
            "publisher": row.publisher,
            "published_on": row.published_on,
            "version": row.version,
            "snapshot_sha256": row.snapshot_sha256,
        }
    )


def evidence_from_row(row: EvidenceRow) -> Evidence:
    return Evidence.model_validate(
        {
            "id": row.id,
            "source_id": row.source_id,
            "parent_element_id": row.parent_element_id,
            "content": row.content,
            "modality": row.modality,
            "location": row.location,
            "bbox": row.bbox,
            "extraction_method": row.extraction_method,
            "content_hash": row.content_hash,
        }
    )


class SourceRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, source_id: UUID) -> Source | None:
        row = self._session.get(SourceRow, source_id)
        return _source_from_row(row) if row else None

    def get_or_add(
        self, source: Source, session_id: UUID | None = None
    ) -> tuple[Source, bool]:
        """Return the stored source for this work, adding it if absent.

        The bool is True when a new row was added. The lineage key is unique,
        so spellings of one work (DOI URL and bare DOI, for example) are stored
        once. The first copy wins. With `session_id` the work is a session's own
        upload: its key carries the session, so it never matches a global work or
        another session's copy.
        """
        key = lineage_key(source.origin)
        if session_id is not None:
            key = f"session:{session_id}:{key}"
        existing = self._session.scalar(
            select(SourceRow).where(SourceRow.lineage_key == key)
        )
        if existing is not None:
            return _source_from_row(existing), False

        tier = assign_tier(source.source_type, source.origin)
        row = SourceRow(
            id=source.id,
            source_type=source.source_type.value,
            origin=source.origin,
            lineage_key=key,
            publisher=source.publisher,
            published_on=source.published_on,
            version=source.version,
            snapshot_sha256=source.snapshot_sha256,
            credibility_tier=tier.tier.value,
            credibility_rationale=tier.rationale,
            session_id=session_id,
        )
        try:
            with self._session.begin_nested():
                self._session.add(row)
        except IntegrityError:
            # Parallel workers can store the same work between our lookup and insert.
            # The other copy is committed by now, so it is the one to keep.
            winner = self._session.scalar(
                select(SourceRow).where(SourceRow.lineage_key == key)
            )
            if winner is None:
                raise
            return _source_from_row(winner), False
        return source, True


class EvidenceRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, evidence_id: UUID) -> Evidence | None:
        row = self._session.get(EvidenceRow, evidence_id)
        return evidence_from_row(row) if row else None

    def find_id(
        self,
        content_hash: str,
        parent_element_id: UUID | None,
        session_id: UUID | None = None,
    ) -> UUID | None:
        """Id of the stored row with this hash under this parent (None: top level).

        Only rows of the same scope match: global with None, one session with its id.
        """
        same_parent = (
            EvidenceRow.parent_element_id.is_(None)
            if parent_element_id is None
            else EvidenceRow.parent_element_id == parent_element_id
        )
        same_scope = (
            EvidenceRow.session_id.is_(None)
            if session_id is None
            else EvidenceRow.session_id == session_id
        )
        return self._session.scalar(
            select(EvidenceRow.id).where(
                EvidenceRow.content_hash == content_hash, same_parent, same_scope
            )
        )

    def get_or_add(
        self,
        evidence: Evidence,
        embedding: Sequence[float] | None = None,
        session_id: UUID | None = None,
    ) -> tuple[Evidence, bool]:
        """Return the stored evidence with this content hash, adding it if absent.

        The bool is True when a new row was added. A repeated top-level passage, for
        example from a mirror of the same document, returns the first copy. A child
        row (a figure's description) is matched only under its own parent, so the
        same text under another figure is stored again.
        `embedding` is stored with a new row; it must have EMBEDDING_DIMENSION
        values. The full-text index needs no value here: it is built on content.
        """
        if embedding is not None and len(embedding) != EMBEDDING_DIMENSION:
            raise ValueError(
                f"embedding has {len(embedding)} values, expected {EMBEDDING_DIMENSION}"
            )
        existing = self.find_id(
            evidence.content_hash, evidence.parent_element_id, session_id
        )
        if existing is not None:
            row = self._session.get(EvidenceRow, existing)
            assert row is not None  # the id was just read from this table
            return evidence_from_row(row), False

        row = EvidenceRow(
            id=evidence.id,
            source_id=evidence.source_id,
            parent_element_id=evidence.parent_element_id,
            content=evidence.content,
            modality=evidence.modality.value,
            location=evidence.location.model_dump(mode="json"),
            bbox=_bbox_json(evidence.bbox),
            extraction_method=evidence.extraction_method,
            content_hash=evidence.content_hash,
            embedding=list(embedding) if embedding is not None else None,
            session_id=session_id,
        )
        try:
            with self._session.begin_nested():
                self._session.add(row)
        except IntegrityError:
            # Parallel workers can store the same passage between our lookup and insert.
            # The stored copy is the one to use, as for a normal repeat.
            winner = self.find_id(
                evidence.content_hash, evidence.parent_element_id, session_id
            )
            if winner is None:
                raise
            stored = self._session.get(EvidenceRow, winner)
            assert stored is not None  # the id was just read from this table
            return evidence_from_row(stored), False
        self._session.flush()
        return evidence, True

    def add_occurrence(
        self,
        evidence_id: UUID,
        source_id: UUID,
        location: Location,
        position: int,
        bbox: BoundingBox | None,
        span: Span | None = None,
    ) -> bool:
        """Record one place where stored evidence appears. True if newly recorded.

        One place is (evidence, source, location, position): re-ingesting the same
        source adds nothing, while the same text on another page, or at another unit
        of the same page, adds a new place. `bbox` is kept for display only.
        """
        place = location.model_dump(mode="json")
        found = self._session.scalar(
            select(EvidenceOccurrenceRow.id).where(
                EvidenceOccurrenceRow.evidence_id == evidence_id,
                EvidenceOccurrenceRow.source_id == source_id,
                EvidenceOccurrenceRow.location == place,
                EvidenceOccurrenceRow.position == position,
            )
        )
        if found is not None:
            return False
        self._session.add(
            EvidenceOccurrenceRow(
                id=uuid4(),
                evidence_id=evidence_id,
                source_id=source_id,
                location=place,
                position=position,
                bbox=_bbox_json(bbox),
                span=span.model_dump(mode="json") if span is not None else None,
                span_kind=span.kind if span is not None else None,
            )
        )
        self._session.flush()
        return True


def _bbox_json(bbox: BoundingBox | None) -> dict[str, float] | None:
    return bbox.model_dump(mode="json") if bbox is not None else None
