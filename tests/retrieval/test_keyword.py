from datetime import date
from uuid import UUID, uuid4

import pytest

from substantiate.domain.enums import Modality, SourceType
from substantiate.retrieval.filters import Filters
from substantiate.retrieval.keyword import Bm25Retriever, IndexedEvidence

NO_FILTER = Filters()


def _item(
    content: str,
    *,
    evidence_id: UUID | None = None,
    published_on: date | None = None,
    source_type: SourceType = SourceType.PEER_REVIEWED_PAPER,
    modality: Modality = Modality.TEXT,
) -> IndexedEvidence:
    return IndexedEvidence(
        evidence_id=evidence_id or uuid4(),
        content=content,
        source_type=source_type,
        published_on=published_on,
        modality=modality,
    )


def test_ranks_the_document_containing_the_query_terms_first() -> None:
    cat = _item("The cat sat on the mat.")
    dog = _item("A dog chased a ball across the park.")
    retriever = Bm25Retriever([dog, cat])

    hits = retriever.retrieve("cat on a mat", NO_FILTER, k=2)

    assert [hit.evidence_id for hit in hits] == [cat.evidence_id]
    assert hits[0].content == cat.content
    assert hits[0].score > 0


def test_stemming_matches_inflected_forms() -> None:
    # "retrieving" and "retrieval" share the stem "retriev" with "retrieve".
    doc = _item("Dense retrieve methods score passages.")
    other = _item("Unrelated text about weather and rain.")
    retriever = Bm25Retriever([other, doc])

    hits = retriever.retrieve("retrieving passages", NO_FILTER, k=1)

    assert hits[0].evidence_id == doc.evidence_id


def test_stopword_only_query_returns_nothing() -> None:
    retriever = Bm25Retriever([_item("The cat sat on the mat.")])

    assert retriever.retrieve("the of and", NO_FILTER, k=5) == []


def test_documents_without_a_query_term_are_not_hits() -> None:
    retriever = Bm25Retriever([_item("alpha beta"), _item("gamma delta")])

    hits = retriever.retrieve("alpha", NO_FILTER, k=10)

    assert len(hits) == 1


def test_filters_exclude_documents_before_ranking() -> None:
    old = _item("quarterly revenue growth", published_on=date(2010, 1, 1))
    new = _item("quarterly revenue growth", published_on=date(2025, 1, 1))
    retriever = Bm25Retriever([old, new])

    hits = retriever.retrieve(
        "quarterly revenue",
        Filters(published_from=date(2020, 1, 1)),
        k=5,
    )

    assert [hit.evidence_id for hit in hits] == [new.evidence_id]


def test_k_limits_the_number_of_hits() -> None:
    items = [_item(f"shared term number {index}") for index in range(5)]
    retriever = Bm25Retriever(items)

    assert len(retriever.retrieve("shared term", NO_FILTER, k=2)) == 2


def test_empty_index_returns_no_hits() -> None:
    assert Bm25Retriever([]).retrieve("anything", NO_FILTER, k=3) == []


def test_k_below_one_is_rejected() -> None:
    with pytest.raises(ValueError, match="k must be at least 1"):
        Bm25Retriever([_item("text")]).retrieve("text", NO_FILTER, k=0)
