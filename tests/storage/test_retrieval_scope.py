"""Retrieval reads global passages plus the caller's own session, never another
session's (task 10.3). Default scope None means global only."""

from collections.abc import Sequence
from uuid import UUID, uuid4

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.api.composition import _StoredHybrid, evidence_loader
from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Source
from substantiate.ingestion.elements import Element
from substantiate.ingestion.pipeline import ingest_elements
from substantiate.retrieval.dense import DenseRetriever
from substantiate.retrieval.filters import Filters
from substantiate.storage.orm import EMBEDDING_DIMENSION

ANGLE = [1.0] + [0.0] * (EMBEDDING_DIMENSION - 1)


class FakeEmbedder:
    dimension = EMBEDDING_DIMENSION

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [list(ANGLE) for _ in texts]

    def embed_query(self, text: str) -> list[float]:
        return list(ANGLE)


def _ingest(engine: Engine, origin: str, text: str, scope: UUID | None) -> UUID:
    source = Source(
        id=uuid4(), source_type=SourceType.PEER_REVIEWED_PAPER, origin=origin
    )
    with Session(engine) as db:
        report = ingest_elements(
            db,
            source=source,
            elements=[Element(text=text, modality=Modality.TEXT, page=1)],
            extraction_method="test",
            embedder=FakeEmbedder(),
            session_id=scope,
        )
        evidence_id = _evidence_id(db, report.source_id)
        db.commit()
    return evidence_id


def _evidence_id(db: Session, source_id: UUID) -> UUID:
    from sqlalchemy import select

    from substantiate.storage.orm import EvidenceRow

    return db.scalars(
        select(EvidenceRow.id).where(EvidenceRow.source_id == source_id)
    ).one()


def test_dense_default_scope_sees_only_global_rows(migrated_engine: Engine) -> None:
    global_id = _ingest(migrated_engine, "10.1000/g", "Global passage.", None)
    _ingest(migrated_engine, "upload:a", "Upload passage.", uuid4())

    with Session(migrated_engine) as db:
        hits = DenseRetriever(db, FakeEmbedder()).retrieve("q", Filters(), 10)

    assert [hit.evidence_id for hit in hits] == [global_id]


def test_dense_own_scope_sees_global_and_own_upload_only(
    migrated_engine: Engine,
) -> None:
    mine, theirs = uuid4(), uuid4()
    global_id = _ingest(migrated_engine, "10.1000/g2", "Global two.", None)
    mine_id = _ingest(migrated_engine, "upload:mine", "Mine.", mine)
    _ingest(migrated_engine, "upload:theirs", "Theirs.", theirs)

    with Session(migrated_engine) as db:
        hits = DenseRetriever(db, FakeEmbedder(), scope=mine).retrieve(
            "q", Filters(), 10
        )

    assert {hit.evidence_id for hit in hits} == {global_id, mine_id}


def test_keyword_search_hides_another_sessions_upload(migrated_engine: Engine) -> None:
    mine, theirs = uuid4(), uuid4()
    _ingest(migrated_engine, "upload:secret", "Quarterly forecast secret.", theirs)
    own_id = _ingest(migrated_engine, "upload:own", "Quarterly forecast mine.", mine)

    hits = _StoredHybrid(migrated_engine, FakeEmbedder(), scope=mine).retrieve(
        "quarterly forecast", Filters(), 10
    )

    assert own_id in {hit.evidence_id for hit in hits}
    assert all("secret" not in hit.content for hit in hits)


def test_loader_refuses_another_sessions_evidence(migrated_engine: Engine) -> None:
    theirs = uuid4()
    their_id = _ingest(migrated_engine, "upload:loader", "Loader text.", theirs)

    own_view = evidence_loader(migrated_engine, uuid4())([their_id])
    owner_view = evidence_loader(migrated_engine, theirs)([their_id])

    assert own_view == {}
    assert their_id in owner_view
