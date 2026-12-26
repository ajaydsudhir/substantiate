import math
from collections.abc import Sequence
from uuid import uuid4

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.api.composition import _StoredHybrid
from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Evidence, Location, Source, content_hash
from substantiate.retrieval.filters import Filters
from substantiate.retrieval.interfaces import Hit
from substantiate.storage.orm import EMBEDDING_DIMENSION
from substantiate.storage.repositories import EvidenceRepository, SourceRepository


class FixedEmbedder:
    def __init__(self, vectors: dict[str, list[float]]) -> None:
        self._vectors = vectors

    def embed_query(self, text: str) -> list[float]:
        return self._vectors[text]


def _angle(degrees: float) -> list[float]:
    """Unit vector at this angle; cosine with the query at angle 0 is cos(angle)."""
    vector = [0.0] * EMBEDDING_DIMENSION
    vector[0] = math.cos(math.radians(degrees))
    vector[1] = math.sin(math.radians(degrees))
    return vector


def _store(session: Session, text: str, degrees: float) -> Evidence:
    source = Source(
        id=uuid4(),
        source_type=SourceType.OTHER,
        origin=f"https://example.org/{uuid4()}",
    )
    stored_source, _ = SourceRepository(session).get_or_add(source)
    evidence = Evidence(
        id=uuid4(),
        source_id=stored_source.id,
        content=text,
        modality=Modality.TEXT,
        location=Location(page=1),
        extraction_method="test",
        content_hash=content_hash(text),
    )
    stored, _ = EvidenceRepository(session).get_or_add(evidence, _angle(degrees))
    session.flush()
    return stored


def test_keyword_match_ranks_first_when_dense_prefers_another_passage(
    migrated_engine: Engine,
) -> None:
    with Session(migrated_engine) as db:
        # Dense ranks this first: its vector matches the query exactly, but its text
        # shares no query term.
        _store(db, "A blog that restates the idea in other words.", 0)
        lead = _store(db, "The transformer uses attention to process sequences.", 60)
        db.commit()
    embedder = FixedEmbedder({"transformer attention": _angle(0)})

    hits = _StoredHybrid(migrated_engine, embedder).retrieve(
        "transformer attention", Filters(), 1
    )

    assert [hit.evidence_id for hit in hits] == [lead.id]


def test_empty_store_returns_no_hits(migrated_engine: Engine) -> None:
    embedder = FixedEmbedder({"anything": _angle(0)})

    assert (
        _StoredHybrid(migrated_engine, embedder).retrieve("anything", Filters(), 5)
        == []
    )


class ReverseReranker:
    """Reverses the fused order, to show the reranker's order is the one returned."""

    name = "reverse"

    def __init__(self) -> None:
        self.calls = 0

    def rerank(self, query: str, candidates: Sequence[Hit], k: int) -> list[Hit]:
        self.calls += 1
        return list(reversed(candidates))[:k]


def test_reranker_order_is_returned_when_one_is_given(migrated_engine: Engine) -> None:
    with Session(migrated_engine) as db:
        blog = _store(db, "A blog that restates the idea in other words.", 0)
        lead = _store(db, "The transformer uses attention to process sequences.", 60)
        db.commit()
    embedder = FixedEmbedder({"transformer attention": _angle(0)})
    reranker = ReverseReranker()

    hits = _StoredHybrid(migrated_engine, embedder, reranker).retrieve(
        "transformer attention", Filters(), 1
    )

    # Fusion puts the lead first; the reranker's reversed order puts the blog first.
    assert reranker.calls == 1
    assert [hit.evidence_id for hit in hits] == [blog.id]
    assert lead.id != blog.id


def test_a_failing_reranker_falls_back_to_the_fused_order(
    migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    import substantiate.retrieval.rerank as rerank_module
    from substantiate.api.composition import _LazyCrossEncoder

    calls = {"built": 0}

    class BrokenScorer:
        def __init__(self, *, device: str) -> None:
            calls["built"] += 1
            raise RuntimeError("CUDA error: out of memory")

    monkeypatch.setattr(rerank_module, "CrossEncoderScorer", BrokenScorer)
    with Session(migrated_engine) as db:
        _store(db, "A blog that restates the idea in other words.", 0)
        lead = _store(db, "The transformer uses attention to process sequences.", 60)
        db.commit()
    embedder = FixedEmbedder({"transformer attention": _angle(0)})
    reranker = _LazyCrossEncoder()

    hits = _StoredHybrid(migrated_engine, embedder, reranker).retrieve(
        "transformer attention", Filters(), 1
    )
    again = _StoredHybrid(migrated_engine, embedder, reranker).retrieve(
        "transformer attention", Filters(), 1
    )

    # Fused order returned, failure not raised, model not retried.
    assert [hit.evidence_id for hit in hits] == [lead.id]
    assert [hit.evidence_id for hit in again] == [lead.id]
    assert calls["built"] == 1
