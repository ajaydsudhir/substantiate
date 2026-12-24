import math
from uuid import UUID

import pytest

from substantiate.domain.enums import Modality
from substantiate.retrieval.dense import InMemoryDenseRetriever
from substantiate.retrieval.filters import Filters


class FixedEmbedder:
    def __init__(self, vector: list[float]) -> None:
        self._vector = vector

    def embed_query(self, text: str) -> list[float]:
        return self._vector


A, B, C = UUID(int=1), UUID(int=2), UUID(int=3)


def test_nearest_direction_ranks_first_with_cosine_score() -> None:
    items = [
        (A, "far", [0.0, 1.0]),
        (B, "near", [1.0, 0.1]),
        (C, "same length, same direction", [5.0, 0.0]),
    ]
    retriever = InMemoryDenseRetriever(items, FixedEmbedder([1.0, 0.0]))

    hits = retriever.retrieve("q", Filters(), k=3)

    # Vectors are normalised, so vector length does not change the ranking.
    assert [hit.evidence_id for hit in hits][:1] == [C]
    assert hits[0].score == pytest.approx(1.0)
    assert hits[-1].evidence_id == A
    assert hits[-1].score == pytest.approx(0.0, abs=1e-9)
    assert math.isclose(hits[1].score, 1.0 / math.sqrt(1.01), rel_tol=1e-9)


def test_k_limits_hits_and_empty_index_is_empty() -> None:
    retriever = InMemoryDenseRetriever(
        [(A, "a", [1.0, 0.0]), (B, "b", [0.0, 1.0])], FixedEmbedder([1.0, 0.0])
    )

    assert len(retriever.retrieve("q", Filters(), k=1)) == 1
    assert (
        InMemoryDenseRetriever([], FixedEmbedder([1.0])).retrieve("q", Filters(), k=3)
        == []
    )


def test_mismatched_dimensions_and_zero_vectors_are_refused() -> None:
    with pytest.raises(ValueError, match="zero length"):
        InMemoryDenseRetriever([(A, "a", [0.0, 0.0])], FixedEmbedder([1.0, 0.0]))

    retriever = InMemoryDenseRetriever([(A, "a", [1.0, 0.0])], FixedEmbedder([1.0]))
    with pytest.raises(ValueError, match="dimension"):
        retriever.retrieve("q", Filters(), k=1)

    with pytest.raises(ValueError, match="k must be at least 1"):
        InMemoryDenseRetriever([(A, "a", [1.0])], FixedEmbedder([1.0])).retrieve(
            "q", Filters(), k=0
        )


def test_filters_are_refused_rather_than_silently_ignored() -> None:
    # Regression: the filters were never applied, so filtered queries returned
    # unfiltered hits. Its items carry no metadata, so refuse instead.
    retriever = InMemoryDenseRetriever([(A, "a", [1.0])], FixedEmbedder([1.0]))
    with pytest.raises(ValueError, match="does not support filters"):
        retriever.retrieve("q", Filters(modalities=frozenset({Modality.TABLE})), k=1)
