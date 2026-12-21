from collections.abc import Sequence
from uuid import UUID

import pytest

from substantiate.retrieval.interfaces import Hit
from substantiate.retrieval.rerank import ScoringReranker


class FakeScorer:
    """Scores each pair by a lookup on the candidate text."""

    def __init__(self, scores: dict[str, float]) -> None:
        self._scores = scores
        self.seen: list[tuple[str, str]] = []

    def score(self, pairs: Sequence[tuple[str, str]]) -> list[float]:
        self.seen.extend(pairs)
        return [self._scores[text] for _, text in pairs]


def _hit(text: str, index: int) -> Hit:
    return Hit(evidence_id=UUID(int=index), content=text, score=0.0)


def test_orders_by_cross_encoder_score_and_keeps_top_k() -> None:
    candidates = [_hit("weak", 1), _hit("strong", 2), _hit("medium", 3)]
    reranker = ScoringReranker(FakeScorer({"weak": 0.1, "strong": 0.9, "medium": 0.5}))

    hits = reranker.rerank("q", candidates, k=2)

    assert [hit.content for hit in hits] == ["strong", "medium"]
    assert hits[0].score == pytest.approx(0.9)
    assert hits[0].evidence_id == UUID(int=2)


def test_every_candidate_is_scored_with_the_query() -> None:
    scorer = FakeScorer({"a": 1.0, "b": 2.0})
    ScoringReranker(scorer).rerank("the question", [_hit("a", 1), _hit("b", 2)], k=2)

    assert scorer.seen == [("the question", "a"), ("the question", "b")]


def test_k_larger_than_candidates_returns_all() -> None:
    reranker = ScoringReranker(FakeScorer({"a": 1.0}))

    assert len(reranker.rerank("q", [_hit("a", 1)], k=10)) == 1


def test_no_candidates_returns_nothing_and_scores_nothing() -> None:
    scorer = FakeScorer({})

    assert ScoringReranker(scorer).rerank("q", [], k=5) == []
    assert scorer.seen == []


def test_scorer_returning_the_wrong_number_of_scores_is_an_error() -> None:
    class ShortScorer:
        def score(self, pairs: Sequence[tuple[str, str]]) -> list[float]:
            return [1.0]

    with pytest.raises(ValueError, match="returned 1 scores for 2 pairs"):
        ScoringReranker(ShortScorer()).rerank("q", [_hit("a", 1), _hit("b", 2)], k=2)


def test_k_below_one_is_rejected() -> None:
    with pytest.raises(ValueError, match="k must be at least 1"):
        ScoringReranker(FakeScorer({"a": 1.0})).rerank("q", [_hit("a", 1)], k=0)
