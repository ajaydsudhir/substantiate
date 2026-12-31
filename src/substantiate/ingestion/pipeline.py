"""Idempotent ingest: source, chunk, embed new text, index. Re-running changes nothing.

Each unit is looked up by its content hash first. A hash already stored is
reused and not embedded again. A hash seen earlier in the same run is reused
too. Only new texts go to the embedder, in one call, so batching stays in the
embedder. A child element (a table cell) gets its parent's row as
`parent_element_id`; parents come before children in parser output, so the
parent row exists when the child is inserted. Every place a unit occurs is also
recorded in `evidence_occurrences`, so a passage repeated across pages or
sources keeps all its locations.

The caller owns the transaction. This module never commits, so a failed
document can be rolled back as a whole.
"""

from dataclasses import dataclass
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy.orm import Session

from substantiate.domain.evidence import BoundingBox, Evidence, Location, Source
from substantiate.domain.evidence import content_hash as hash_text
from substantiate.domain.spans import CellSpan, LineSpan, PageBBoxSpan, Span
from substantiate.ingestion.chunker import DEFAULT_MAX_CHARS, Unit, chunk
from substantiate.ingestion.elements import Element
from substantiate.ingestion.embedding import Embedder
from substantiate.storage.repositories import EvidenceRepository, SourceRepository


@dataclass(frozen=True)
class IngestReport:
    source_id: UUID
    source_created: bool
    units: int
    evidence_created: int
    evidence_reused: int

    @property
    def embedded(self) -> int:
        """Texts sent to the embedder: exactly the new evidence rows."""
        return self.evidence_created


def _bbox(unit: Unit) -> BoundingBox | None:
    if unit.bbox is None:
        return None
    try:
        return BoundingBox(
            x0=unit.bbox[0], y0=unit.bbox[1], x1=unit.bbox[2], y1=unit.bbox[3]
        )
    except ValidationError:
        return None  # degenerate parser boxes are dropped, not stored


def _span(unit: Unit, elements: list[Element]) -> Span | None:
    """The span of a place, from what its element knows. None when nothing is known."""
    element = elements[unit.element_index]
    box = _bbox(unit)
    try:
        if box is not None and unit.page is not None:
            return PageBBoxSpan(page=unit.page, bbox=box)
        if element.cell_range is not None:
            return CellSpan(ref=element.cell_range)
        if element.line_range is not None:
            start, end = element.line_range
            return LineSpan(start=start, end=end)
    except ValidationError:
        return None  # a malformed reference is not stored as a span
    return None


def _location(unit: Unit, elements: list[Element]) -> Location:
    return Location(
        page=unit.page,
        section=unit.section,
        image_path=elements[unit.element_index].image_path,
    )


def ingest_elements(
    session: Session,
    *,
    source: Source,
    elements: list[Element],
    extraction_method: str,
    embedder: Embedder,
    max_chars: int = DEFAULT_MAX_CHARS,
    session_id: UUID | None = None,
) -> IngestReport:
    """Store one source's passages. With `session_id` they are that session's uploads:
    visible only to it and removed at its purge. Without, they are global."""
    stored_source, source_created = SourceRepository(session).get_or_add(
        source, session_id
    )
    units = chunk(elements, max_chars=max_chars)
    evidence = EvidenceRepository(session)

    # Reuse is scoped like storage: a unit matches only a row with the same text
    # under the same parent. Parents come first, so each parent id is known in time.
    planned: dict[tuple[UUID | None, str], UUID] = {}  # (parent, hash) -> evidence id
    first_unit_of: dict[int, UUID] = {}
    unit_ids: list[UUID] = []
    new_units: list[tuple[UUID, Unit, str, UUID | None]] = []
    reused = 0
    for unit in units:
        digest = hash_text(unit.text)
        parent_index = elements[unit.element_index].parent
        parent_id = (
            first_unit_of.get(parent_index) if parent_index is not None else None
        )
        key = (parent_id, digest)
        if key in planned:
            unit_id = planned[key]
            reused += 1
        else:
            existing = evidence.find_id(digest, parent_id, session_id)
            if existing is not None:
                unit_id = existing
                reused += 1
            else:
                unit_id = uuid4()
                new_units.append((unit_id, unit, digest, parent_id))
            planned[key] = unit_id
        unit_ids.append(unit_id)
        first_unit_of.setdefault(unit.element_index, unit_id)

    vectors = embedder.embed([unit.text for _, unit, _, _ in new_units])

    created = 0
    for (new_id, unit, digest, parent_id), vector in zip(
        new_units, vectors, strict=True
    ):
        row = Evidence(
            id=new_id,
            source_id=stored_source.id,
            parent_element_id=parent_id,
            content=unit.text,
            modality=unit.modality,
            location=_location(unit, elements),
            bbox=_bbox(unit),
            extraction_method=extraction_method,
            content_hash=digest,
        )
        _, was_added = evidence.get_or_add(row, vector, session_id)
        if was_added:
            created += 1

    # Every unit's place is recorded, new or reused, so a repeated passage keeps
    # all its locations. Re-ingesting the same source adds no places.
    for position, (unit, unit_id) in enumerate(zip(units, unit_ids, strict=True)):
        evidence.add_occurrence(
            unit_id,
            stored_source.id,
            _location(unit, elements),
            position,
            _bbox(unit),
            span=_span(unit, elements),
        )

    return IngestReport(
        source_id=stored_source.id,
        source_created=source_created,
        units=len(units),
        evidence_created=created,
        evidence_reused=reused,
    )
