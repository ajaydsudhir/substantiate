from uuid import uuid4

import numpy as np
import pytest

from substantiate.retrieval.filters import Filters
from substantiate.retrieval.late_interaction import (
    LateInteractionRetriever,
    PageVectors,
    maxsim,
)

NO_FILTER = Filters()


def _unit(rows: list[list[float]]) -> np.ndarray:
    array = np.asarray(rows, dtype=np.float32)
    return array / np.linalg.norm(array, axis=1, keepdims=True)


def test_maxsim_takes_the_best_patch_per_query_token_and_sums() -> None:
    query = _unit([[1, 0], [0, 1]])
    page = _unit([[1, 0], [0.6, 0.8], [0, 1]])

    assert maxsim(query, page) == pytest.approx(2.0)


def test_maxsim_with_one_query_token_is_its_best_patch_cosine() -> None:
    query = _unit([[1, 0]])
    page = _unit([[0, 1], [0.6, 0.8]])

    assert maxsim(query, page) == pytest.approx(0.6)


def test_maxsim_accepts_float16_vectors() -> None:
    query = _unit([[1, 0]]).astype(np.float16)
    page = _unit([[1, 0], [0, 1]]).astype(np.float16)

    assert maxsim(query, page) == pytest.approx(1.0, abs=1e-3)


def test_exact_retrieval_orders_pages_by_maxsim() -> None:
    best, worse = uuid4(), uuid4()
    pages = [
        PageVectors(worse, _unit([[0, 1]])),
        PageVectors(best, _unit([[1, 0]])),
    ]
    retriever = LateInteractionRetriever(pages, encode_query=lambda _: _unit([[1, 0]]))

    hits = retriever.retrieve("q", NO_FILTER, 2)

    assert [h.evidence_id for h in hits] == [best, worse]
    assert hits[0].score > hits[1].score


def test_candidate_stage_limits_what_maxsim_scores() -> None:
    # The mean vector of `pooled` points at the query, but its patches score
    # worse than `exact` under MaxSim. With one candidate, only `pooled` is scored.
    pooled, exact = uuid4(), uuid4()
    pages = [
        PageVectors(exact, _unit([[1, 0], [0, 1]])),
        PageVectors(pooled, _unit([[0.7, 0.7], [0.7, 0.7]])),
    ]
    retriever = LateInteractionRetriever(
        pages, encode_query=lambda _: _unit([[1, 0]]), candidates=1
    )

    hits = retriever.retrieve("q", NO_FILTER, 10)

    assert [h.evidence_id for h in hits] == [pooled]


def test_mean_pool_only_ranks_by_the_pooled_cosine() -> None:
    pooled, exact = uuid4(), uuid4()
    pages = [
        PageVectors(exact, _unit([[1, 0], [0, 1]])),
        PageVectors(pooled, _unit([[0.7, 0.7], [0.7, 0.7]])),
    ]
    retriever = LateInteractionRetriever(
        pages,
        encode_query=lambda _: _unit([[1, 0]]),
        candidates=2,
        rerank=False,
    )

    hits = retriever.retrieve("q", NO_FILTER, 2)

    assert hits[0].evidence_id == pooled


def test_k_limits_the_hits_returned() -> None:
    pages = [PageVectors(uuid4(), _unit([[1, 0]])) for _ in range(3)]
    retriever = LateInteractionRetriever(pages, encode_query=lambda _: _unit([[1, 0]]))

    assert len(retriever.retrieve("q", NO_FILTER, 2)) == 2


def test_an_empty_index_is_refused() -> None:
    with pytest.raises(ValueError, match="no pages"):
        LateInteractionRetriever([], encode_query=lambda _: _unit([[1, 0]]))


def test_mean_pool_needs_candidates() -> None:
    pages = [PageVectors(uuid4(), _unit([[1, 0]]))]

    with pytest.raises(ValueError, match="candidates"):
        LateInteractionRetriever(
            pages, encode_query=lambda _: _unit([[1, 0]]), rerank=False
        )


def test_maxsim_reranker_reorders_only_the_given_candidates() -> None:
    from substantiate.retrieval.interfaces import Hit
    from substantiate.retrieval.late_interaction import MaxSimReranker

    weak, strong, unlisted = uuid4(), uuid4(), uuid4()
    patches = {
        weak: _unit([[0, 1]]),
        strong: _unit([[1, 0]]),
        unlisted: _unit([[1, 0]]),
    }
    reranker = MaxSimReranker(patches, encode_query=lambda _: _unit([[1, 0]]))
    candidates = [
        Hit(evidence_id=weak, content="", score=0.9),
        Hit(evidence_id=strong, content="", score=0.1),
    ]

    hits = reranker.rerank("q", candidates, 5)

    assert [h.evidence_id for h in hits] == [strong, weak]
    assert unlisted not in {h.evidence_id for h in hits}


def test_maxsim_reranker_refuses_a_candidate_without_vectors() -> None:
    from substantiate.retrieval.interfaces import Hit
    from substantiate.retrieval.late_interaction import MaxSimReranker

    reranker = MaxSimReranker({}, encode_query=lambda _: _unit([[1, 0]]))

    with pytest.raises(KeyError):
        reranker.rerank("q", [Hit(evidence_id=uuid4(), content="", score=1.0)], 1)
