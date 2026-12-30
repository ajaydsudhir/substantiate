"""Reciprocal rank fusion (Cormack, Clarke and Buettcher, 2009).

Each list contributes 1 / (k + rank) for every document it contains. Only ranks
are used, so the scores of BM25 and cosine similarity never need to be made
comparable. k = 60 is the value from the original paper.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from substantiate.domain.enums import SourceTier

RRF_K = 60


@dataclass(frozen=True)
class TierWeights:
    primary: float = 1.0
    secondary: float = 0.8
    tertiary: float = 0.6
    unrated: float = 0.5

    def for_tier(self, tier: SourceTier) -> float:
        return {
            SourceTier.PRIMARY: self.primary,
            SourceTier.SECONDARY: self.secondary,
            SourceTier.TERTIARY: self.tertiary,
            SourceTier.UNRATED: self.unrated,
        }[tier]


def tier_adjusted_logit(logit: float, tier: SourceTier, weights: TierWeights) -> float:
    """Multiply the odds of relevance by the tier weight: add its log to the logit.

    Working on the logit keeps the full score range and handles negative scores,
    where a product of probabilities would not. A weight of 1.0 changes nothing.
    """
    return logit + math.log(weights.for_tier(tier))


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[UUID]], *, k: int = RRF_K
) -> list[tuple[UUID, float]]:
    """Fused (document, score) pairs, best first.

    A document appears at most once per list, at its first rank. Ties keep the
    order in which the documents were first seen, so the output is deterministic.
    """
    if k < 1:
        raise ValueError("k must be at least 1")
    scores: dict[UUID, float] = {}
    for ranking in rankings:
        seen: set[UUID] = set()
        for rank, document in enumerate(ranking, start=1):
            if document in seen:
                continue
            seen.add(document)
            scores[document] = scores.get(document, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: item[1], reverse=True)
