"""Repositories convert between domain models and rows. They never commit:
the caller owns the transaction."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from substantiate.domain.evidence import BoundingBox, Evidence, Source
from substantiate.domain.independence import lineage_key
from substantiate.domain.tiering import assign_tier
from substantiate.storage.orm import EvidenceRow, SourceRow


def _source_from_row(row: SourceRow) -> Source:
    return Source.model_validate(
        {
            "id": row.id,
            "source_type": row.source_type,
            "origin": row.origin,
            "publisher": row.publisher,
            "published_on": row.published_on,
            "version": row.version,
        }
    )


def _evidence_from_row(row: EvidenceRow) -> Evidence:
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

    def get_or_add(self, source: Source) -> tuple[Source, bool]:
        """Return the stored source for this work, adding it if absent.

        The bool is True when a new row was added. The lineage key is unique,
        so spellings of one work (DOI URL and bare DOI, for example) are stored
        once. The first copy wins.
        """
        key = lineage_key(source.origin)
        existing = self._session.scalar(
            select(SourceRow).where(SourceRow.lineage_key == key)
        )
        if existing is not None:
            return _source_from_row(existing), False

        tier = assign_tier(source.source_type, source.origin)
        self._session.add(
            SourceRow(
                id=source.id,
                source_type=source.source_type.value,
                origin=source.origin,
                lineage_key=key,
                publisher=source.publisher,
                published_on=source.published_on,
                version=source.version,
                credibility_tier=tier.tier.value,
                credibility_rationale=tier.rationale,
            )
        )
        self._session.flush()
        return source, True


class EvidenceRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, evidence_id: UUID) -> Evidence | None:
        row = self._session.get(EvidenceRow, evidence_id)
        return _evidence_from_row(row) if row else None

    def get_by_hash(self, content_hash: str) -> Evidence | None:
        row = self._session.scalar(
            select(EvidenceRow).where(EvidenceRow.content_hash == content_hash)
        )
        return _evidence_from_row(row) if row else None

    def get_or_add(self, evidence: Evidence) -> tuple[Evidence, bool]:
        """Return the stored evidence with this content hash, adding it if absent.

        The bool is True when a new row was added. A repeated passage, for
        example from a mirror of the same document, returns the first copy.
        """
        existing = self.get_by_hash(evidence.content_hash)
        if existing is not None:
            return existing, False

        self._session.add(
            EvidenceRow(
                id=evidence.id,
                source_id=evidence.source_id,
                parent_element_id=evidence.parent_element_id,
                content=evidence.content,
                modality=evidence.modality.value,
                location=evidence.location.model_dump(mode="json"),
                bbox=_bbox_json(evidence.bbox),
                extraction_method=evidence.extraction_method,
                content_hash=evidence.content_hash,
            )
        )
        self._session.flush()
        return evidence, True


def _bbox_json(bbox: BoundingBox | None) -> dict[str, float] | None:
    return bbox.model_dump(mode="json") if bbox is not None else None
