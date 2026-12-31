"""Session-scoped passages: uploads are invisible to other scopes and purged with
their session; global dedupe is unchanged (migration 3a9e4c2b7d18, task 10.3)."""

from collections.abc import Iterator, Sequence
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Evidence as EvidenceModel
from substantiate.domain.evidence import Location, Source, content_hash
from substantiate.ingestion.elements import Element
from substantiate.ingestion.pipeline import ingest_elements
from substantiate.storage.orm import (
    EMBEDDING_DIMENSION,
    EvidenceOccurrenceRow,
    EvidenceRow,
    SourceRow,
)
from substantiate.storage.repositories import EvidenceRepository, SourceRepository
from substantiate.storage.session_repository import SessionRepository


class FakeEmbedder:
    dimension = EMBEDDING_DIMENSION

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [[1.0] + [0.0] * (EMBEDDING_DIMENSION - 1) for _ in texts]


@pytest.fixture
def session(migrated_engine: Engine) -> Iterator[Session]:
    with Session(migrated_engine) as db:
        yield db
        db.rollback()


def _source(origin: str) -> Source:
    return Source(id=uuid4(), source_type=SourceType.PEER_REVIEWED_PAPER, origin=origin)


def _evidence(source: Source, text: str) -> EvidenceModel:
    return EvidenceModel(
        id=uuid4(),
        source_id=source.id,
        content=text,
        modality=Modality.TEXT,
        location=Location(page=1),
        extraction_method="test",
        content_hash=content_hash(text),
    )


def _ingest(session: Session, origin: str, text: str, session_id: UUID | None) -> UUID:
    source = _source(origin)
    report = ingest_elements(
        session,
        source=source,
        elements=[Element(text=text, modality=Modality.TEXT, page=1)],
        extraction_method="test",
        embedder=FakeEmbedder(),
        session_id=session_id,
    )
    return report.source_id


def _count_evidence(session: Session, scope: UUID | None) -> int:
    where = (
        EvidenceRow.session_id.is_(None)
        if scope is None
        else EvidenceRow.session_id == scope
    )
    return (
        session.scalar(select(func.count()).select_from(EvidenceRow).where(where)) or 0
    )


def test_same_text_in_global_and_session_stores_one_row_each(session: Session) -> None:
    text = "Revenue rose 12 percent."
    global_source = _source("10.1000/global")
    SourceRepository(session).get_or_add(global_source)
    repo = EvidenceRepository(session)
    global_id = repo.get_or_add(_evidence(global_source, text))[0].id
    scoped = uuid4()

    upload = _source("upload:a")
    SourceRepository(session).get_or_add(upload, scoped)
    scoped_id, added = repo.get_or_add(_evidence(upload, text), None, scoped)

    assert added is True
    assert scoped_id.id != global_id
    assert repo.find_id(content_hash(text), None) == global_id
    assert repo.find_id(content_hash(text), None, scoped) == scoped_id.id


def test_two_sessions_with_one_file_do_not_share_rows(session: Session) -> None:
    text = "Shared upload text."
    first, second = uuid4(), uuid4()
    _ingest(session, "upload:same-file", text, first)
    _ingest(session, "upload:same-file", text, second)

    assert _count_evidence(session, first) == 1
    assert _count_evidence(session, second) == 1


def test_global_ingest_still_reuses_global_rows(session: Session) -> None:
    text = "Global passage, deduplicated."
    _ingest(session, "10.1000/dedupe", text, None)
    _ingest(session, "10.1000/dedupe-mirror", text, None)

    rows = session.scalars(select(EvidenceRow).where(EvidenceRow.content == text)).all()
    assert len(rows) == 1
    assert rows[0].session_id is None


def test_session_source_row_carries_its_scope(session: Session) -> None:
    scoped = uuid4()
    source_id = _ingest(session, "upload:scoped", "Scoped text.", scoped)

    row = session.get(SourceRow, source_id)
    assert row is not None
    assert row.session_id == scoped
    assert row.lineage_key.startswith(f"session:{scoped}:")


def test_purge_removes_only_that_sessions_passages_and_places(session: Session) -> None:
    doomed, kept = uuid4(), uuid4()
    doomed_source = _ingest(session, "upload:doomed", "Doomed text.", doomed)
    kept_source = _ingest(session, "upload:kept", "Kept text.", kept)
    global_source = _ingest(session, "10.1000/keep-global", "Global text.", None)

    SessionRepository(session).purge(doomed)

    assert session.get(SourceRow, doomed_source) is None
    assert session.get(SourceRow, kept_source) is not None
    assert session.get(SourceRow, global_source) is not None
    assert _count_evidence(session, doomed) == 0
    assert _count_evidence(session, kept) == 1
    places = session.scalar(
        select(func.count())
        .select_from(EvidenceOccurrenceRow)
        .where(EvidenceOccurrenceRow.source_id == doomed_source)
    )
    assert places == 0


def test_purge_keeps_global_rows_with_identical_text(session: Session) -> None:
    text = "Same words in both scopes."
    doomed = uuid4()
    _ingest(session, "10.1000/keep-same", text, None)
    _ingest(session, "upload:same-words", text, doomed)

    SessionRepository(session).purge(doomed)

    assert _count_evidence(session, None) >= 1
    assert (
        session.scalar(
            select(func.count())
            .select_from(EvidenceRow)
            .where(EvidenceRow.content == text)
        )
        == 1
    )
