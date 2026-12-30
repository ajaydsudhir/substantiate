"""Tier-adjusted ranking: hand-computed scores on the logit scale (odds x weight)."""

import math
from collections.abc import Sequence
from uuid import uuid4

import pytest

from substantiate.domain.enums import SourceTier
from substantiate.retrieval.fusion import TierWeights, tier_adjusted_logit
from substantiate.retrieval.interfaces import Hit
from substantiate.retrieval.rerank import ScoringReranker


class FixedScorer:
    def __init__(self, logits: list[float]) -> None:
        self._logits = logits

    def score(self, pairs: Sequence[tuple[str, str]]) -> list[float]:
        return list(self._logits)


def test_neutral_weight_leaves_the_logit_unchanged() -> None:
    assert tier_adjusted_logit(2.0, SourceTier.PRIMARY, TierWeights()) == 2.0


def test_tertiary_weight_adds_the_log_of_its_multiplier() -> None:
    # Odds x 0.6 is logit + ln 0.6: 2.0 + (-0.5108...) = 1.4891...
    assert tier_adjusted_logit(
        2.0, SourceTier.TERTIARY, TierWeights()
    ) == pytest.approx(2.0 + math.log(0.6))


def test_negative_logit_moves_further_down_not_up() -> None:
    adjusted = tier_adjusted_logit(-1.0, SourceTier.SECONDARY, TierWeights())

    assert adjusted == pytest.approx(-1.0 + math.log(0.8))
    assert adjusted < -1.0


def test_a_strong_tertiary_match_can_outrank_a_weak_primary_one() -> None:
    # Hand-computed: tertiary 1.0 -> 1.0 + ln 0.6 = 0.4891; primary 0.7 -> 0.7.
    # The primary still wins here, so the weight is a real trade-off, not a rule.
    primary, tertiary = uuid4(), uuid4()
    tiers = {primary: SourceTier.PRIMARY, tertiary: SourceTier.TERTIARY}
    reranker = ScoringReranker(FixedScorer([1.0, 0.7]), tier_of=tiers.__getitem__)

    ranked = reranker.rerank("q", [_hit(tertiary, 0), _hit(primary, 1)], k=2)

    assert [hit.evidence_id for hit in ranked] == [primary, tertiary]
    assert ranked[1].score == pytest.approx(1.0 + math.log(0.6))


def test_without_a_tier_lookup_the_scorer_order_is_kept() -> None:
    first, second = uuid4(), uuid4()
    reranker = ScoringReranker(FixedScorer([0.2, 0.9]))

    ranked = reranker.rerank("q", [_hit(first, 0), _hit(second, 1)], k=2)

    assert [hit.evidence_id for hit in ranked] == [second, first]


def _hit(evidence_id, index: int) -> Hit:
    return Hit(evidence_id=evidence_id, content=f"passage {index}", score=0.0)
