import math
from collections.abc import Iterator
from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Evidence, Location, Source, content_hash
from substantiate.retrieval.dense import DenseRetriever
from substantiate.retrieval.filters import Filters
from substantiate.storage.orm import EMBEDDING_DIMENSION
from substantiate.storage.repositories import EvidenceRepository, SourceRepository


class FixedEmbedder:
    """Returns a known vector for each query text."""

    def __init__(self, vectors: dict[str, list[float]]) -> None:
        self._vectors = vectors

    def embed_query(self, text: str) -> list[float]:
        return self._vectors[text]


@pytest.fixture
def session(migrated_engine: Engine) -> Iterator[Session]:
    with Session(migrated_engine) as db:
        yield db
        db.rollback()


def _angle(degrees: float) -> list[float]:
    """Unit vector at this angle in the first two dimensions.

    Cosine similarity with the query at angle 0 is cos(angle), so the ranking
    is exact and has no ties.
    """
    vector = [0.0] * EMBEDDING_DIMENSION
    vector[0] = math.cos(math.radians(degrees))
    vector[1] = math.sin(math.radians(degrees))
    return vector


def _store(
    session: Session,
    text: str,
    degrees: float,
    *,
    source_type: SourceType = SourceType.PEER_REVIEWED_PAPER,
    published_on: date | None = None,
    modality: Modality = Modality.TEXT,
) -> Evidence:
    source = Source(
        id=uuid4(),
        source_type=source_type,
        origin=f"https://example.org/{uuid4()}",
        published_on=published_on,
    )
    stored_source, _ = SourceRepository(session).get_or_add(source)
    evidence = Evidence(
        id=uuid4(),
        source_id=stored_source.id,
        content=text,
        modality=modality,
        location=Location(page=1),
        extraction_method="test",
        content_hash=content_hash(text),
    )
    stored, _ = EvidenceRepository(session).get_or_add(evidence, _angle(degrees))
    session.flush()
    return stored


def _retriever(session: Session) -> DenseRetriever:
    return DenseRetriever(session, FixedEmbedder({"q": _angle(0)}))


NO_FILTER = Filters()


def test_nearest_vector_ranks_first_with_cosine_score(session: Session) -> None:
    near = _store(session, "near passage", 10)
    far = _store(session, "far passage", 60)

    hits = _retriever(session).retrieve("q", NO_FILTER, k=2)

    assert [hit.evidence_id for hit in hits] == [near.id, far.id]
    assert hits[0].score == pytest.approx(math.cos(math.radians(10)), abs=1e-3)
    assert hits[0].content == "near passage"


def test_k_limits_the_hits(session: Session) -> None:
    for degrees in (5, 10, 15, 20):
        _store(session, f"passage at {degrees}", degrees)

    assert len(_retriever(session).retrieve("q", NO_FILTER, k=3)) == 3


def test_rows_without_an_embedding_are_not_returned(session: Session) -> None:
    _store(session, "embedded passage", 30)
    unembedded = Evidence(
        id=uuid4(),
        source_id=_store(session, "anchor", 90).source_id,
        content="no vector here",
        modality=Modality.TEXT,
        location=Location(page=2),
        extraction_method="test",
        content_hash=content_hash("no vector here"),
    )
    EvidenceRepository(session).get_or_add(unembedded, None)
    session.flush()

    texts = [hit.content for hit in _retriever(session).retrieve("q", NO_FILTER, k=10)]

    assert "no vector here" not in texts
    assert "embedded passage" in texts


def test_empty_store_returns_no_hits(session: Session) -> None:
    assert _retriever(session).retrieve("q", NO_FILTER, k=5) == []


def test_k_below_one_is_rejected(session: Session) -> None:
    with pytest.raises(ValueError, match="k must be at least 1"):
        _retriever(session).retrieve("q", NO_FILTER, k=0)


def test_restrictive_filter_still_returns_k_rows(session: Session) -> None:
    # 40 nearer passages are the wrong source type. The test checks the result,
    # not the plan: the three preprints must come back, whichever plan runs.
    for index in range(40):
        _store(session, f"paper passage {index}", index * 0.5)
    preprints = [
        _store(
            session,
            f"preprint passage {index}",
            80 + index,
            source_type=SourceType.PREPRINT,
        )
        for index in range(3)
    ]

    hits = _retriever(session).retrieve(
        "q", Filters(source_types=frozenset({SourceType.PREPRINT})), k=3
    )

    assert [hit.evidence_id for hit in hits] == [item.id for item in preprints]


def test_date_filter_matches_the_python_rule(session: Session) -> None:
    dated = {
        "old": _store(session, "old text", 5, published_on=date(2010, 1, 1)),
        "mid": _store(session, "mid text", 10, published_on=date(2020, 1, 1)),
        "new": _store(session, "new text", 15, published_on=date(2025, 1, 1)),
    }
    undated = _store(session, "undated text", 20, published_on=None)
    filters = Filters(published_from=date(2015, 1, 1), published_to=date(2022, 1, 1))

    hit_ids = {
        hit.evidence_id for hit in _retriever(session).retrieve("q", filters, k=10)
    }

    assert hit_ids == {dated["mid"].id}
    assert undated.id not in hit_ids


def test_modality_filter_restricts_to_requested_kinds(session: Session) -> None:
    table = _store(session, "table cell", 5, modality=Modality.TABLE)
    _store(session, "body text", 1, modality=Modality.TEXT)

    hits = _retriever(session).retrieve(
        "q", Filters(modalities=frozenset({Modality.TABLE})), k=5
    )

    assert [hit.evidence_id for hit in hits] == [table.id]


def test_sql_filters_agree_with_the_python_rule(session: Session) -> None:
    rows = [
        (SourceType.PEER_REVIEWED_PAPER, date(2010, 1, 1), Modality.TEXT),
        (SourceType.PREPRINT, date(2020, 6, 1), Modality.TABLE),
        (SourceType.PREPRINT, None, Modality.TEXT),
        (SourceType.NEWS_ARTICLE, date(2025, 3, 1), Modality.FIGURE),
        (SourceType.PEER_REVIEWED_PAPER, date(2022, 1, 1), Modality.CHART),
    ]
    stored = [
        (
            _store(
                session,
                f"row {index}",
                float(index),
                source_type=kind,
                published_on=when,
                modality=modality,
            ),
            kind,
            when,
            modality,
        )
        for index, (kind, when, modality) in enumerate(rows)
    ]
    filter_sets = [
        Filters(),
        Filters(published_from=date(2015, 1, 1)),
        Filters(published_to=date(2021, 1, 1)),
        Filters(source_types=frozenset({SourceType.PREPRINT})),
        Filters(
            published_from=date(2020, 1, 1),
            modalities=frozenset({Modality.TABLE, Modality.CHART}),
        ),
    ]
    for filters in filter_sets:
        expected = {
            evidence.id
            for evidence, kind, when, modality in stored
            if filters.matches(source_type=kind, published_on=when, modality=modality)
        }

        got = {
            hit.evidence_id for hit in _retriever(session).retrieve("q", filters, 50)
        }

        assert got == expected, filters
