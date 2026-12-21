from collections.abc import Sequence
from uuid import UUID

import pytest

from substantiate.retrieval.filters import Filters
from substantiate.retrieval.hybrid import HybridConfig, HybridRetriever
from substantiate.retrieval.interfaces import Hit

A, B, C, D = (UUID(int=index) for index in range(1, 5))
NO_FILTER = Filters()


class FakeStage:
    def __init__(self, name: str, ranked: list[UUID]) -> None:
        self.name = name
        self._ranked = ranked
        self.calls: list[int] = []

    def retrieve(self, query: str, filters: Filters, k: int) -> list[Hit]:
        self.calls.append(k)
        return [
            Hit(evidence_id=doc, content=f"text {doc.int}", score=1.0 / (i + 1))
            for i, doc in enumerate(self._ranked[:k])
        ]


class ReverseReranker:
    """Reverses the candidates, so a test can see that the reranker ran."""

    name = "reverse"

    def __init__(self) -> None:
        self.calls: list[tuple[str, list[UUID], int]] = []

    def rerank(self, query: str, candidates: Sequence[Hit], k: int) -> list[Hit]:
        self.calls.append((query, [c.evidence_id for c in candidates], k))
        return list(reversed(candidates))[:k]


def _ids(hits: list[Hit]) -> list[UUID]:
    return [hit.evidence_id for hit in hits]


def _retriever(
    config: HybridConfig,
    keyword: FakeStage | None = None,
    dense: FakeStage | None = None,
    reranker: ReverseReranker | None = None,
) -> HybridRetriever:
    return HybridRetriever(
        config=config, keyword=keyword, dense=dense, reranker=reranker
    )


def test_fuses_both_stages_then_reranks() -> None:
    keyword = FakeStage("keyword", [A, B, C])
    dense = FakeStage("dense", [B, D, A])
    reranker = ReverseReranker()

    hits = _retriever(HybridConfig(candidates=3), keyword, dense, reranker).retrieve(
        "q", NO_FILTER, k=4
    )

    # Fused order: B (1/61 + 1/62), A (1/63 + 1/61), D (1/62), C (1/63).
    # The pool passed to the reranker is capped at `candidates` (3), so C is
    # dropped before reranking. The reranker reverses what it receives.
    assert reranker.calls[0][1] == [B, A, D]
    assert _ids(hits) == [D, A, B]


def test_each_stage_is_asked_for_the_candidate_count() -> None:
    keyword = FakeStage("keyword", [A])
    dense = FakeStage("dense", [A])

    _retriever(HybridConfig(candidates=7, use_rerank=False), keyword, dense).retrieve(
        "q", NO_FILTER, k=1
    )

    assert keyword.calls == [7]
    assert dense.calls == [7]


def test_keyword_off_leaves_only_the_dense_stage() -> None:
    keyword = FakeStage("keyword", [C])
    dense = FakeStage("dense", [A, B])

    hits = _retriever(
        HybridConfig(use_keyword=False, use_rerank=False), keyword, dense
    ).retrieve("q", NO_FILTER, k=2)

    assert keyword.calls == []
    assert _ids(hits) == [A, B]


def test_dense_off_leaves_only_the_keyword_stage() -> None:
    keyword = FakeStage("keyword", [C, A])
    dense = FakeStage("dense", [A])

    hits = _retriever(
        HybridConfig(use_dense=False, use_rerank=False), keyword, dense
    ).retrieve("q", NO_FILTER, k=2)

    assert dense.calls == []
    assert _ids(hits) == [C, A]


def test_fusion_off_interleaves_the_lists_by_rank_dense_first() -> None:
    keyword = FakeStage("keyword", [C, D])
    dense = FakeStage("dense", [A, B])

    hits = _retriever(
        HybridConfig(use_fusion=False, use_rerank=False), keyword, dense
    ).retrieve("q", NO_FILTER, k=4)

    assert _ids(hits) == [A, C, B, D]


def test_fusion_off_skips_a_document_already_placed() -> None:
    keyword = FakeStage("keyword", [A, C])
    dense = FakeStage("dense", [A, B])

    hits = _retriever(
        HybridConfig(use_fusion=False, use_rerank=False), keyword, dense
    ).retrieve("q", NO_FILTER, k=3)

    assert _ids(hits) == [A, B, C]


def test_rerank_off_returns_the_fused_order_and_never_calls_the_reranker() -> None:
    keyword = FakeStage("keyword", [A, B])
    dense = FakeStage("dense", [A, B])
    reranker = ReverseReranker()

    hits = _retriever(
        HybridConfig(use_rerank=False), keyword, dense, reranker
    ).retrieve("q", NO_FILTER, k=2)

    assert reranker.calls == []
    assert _ids(hits) == [A, B]


def test_k_limits_the_output_after_reranking() -> None:
    dense = FakeStage("dense", [A, B, C])

    hits = _retriever(
        HybridConfig(use_keyword=False), dense=dense, reranker=ReverseReranker()
    ).retrieve("q", NO_FILTER, k=1)

    assert len(hits) == 1


def test_no_candidates_means_no_hits_and_no_rerank() -> None:
    reranker = ReverseReranker()

    hits = _retriever(
        HybridConfig(use_keyword=False), dense=FakeStage("dense", []), reranker=reranker
    ).retrieve("q", NO_FILTER, k=3)

    assert hits == []
    assert reranker.calls == []


def test_config_rejects_no_first_stage_and_bad_counts() -> None:
    with pytest.raises(ValueError, match="at least one first stage"):
        HybridConfig(use_keyword=False, use_dense=False)
    with pytest.raises(ValueError, match="candidates must be at least 1"):
        HybridConfig(candidates=0)


def test_enabled_components_must_be_supplied() -> None:
    with pytest.raises(ValueError, match="no keyword retriever"):
        HybridRetriever(
            config=HybridConfig(), dense=FakeStage("d", []), reranker=ReverseReranker()
        )
    with pytest.raises(ValueError, match="no dense retriever"):
        HybridRetriever(
            config=HybridConfig(),
            keyword=FakeStage("k", []),
            reranker=ReverseReranker(),
        )
    with pytest.raises(ValueError, match="no reranker"):
        HybridRetriever(
            config=HybridConfig(), keyword=FakeStage("k", []), dense=FakeStage("d", [])
        )


def test_k_below_one_is_rejected() -> None:
    with pytest.raises(ValueError, match="k must be at least 1"):
        _retriever(
            HybridConfig(use_keyword=False, use_rerank=False),
            dense=FakeStage("d", []),
        ).retrieve("q", NO_FILTER, k=0)
