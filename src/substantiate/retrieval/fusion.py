"""Reciprocal rank fusion (Cormack, Clarke and Buettcher, 2009).

Each list contributes 1 / (k + rank) for every document it contains. Only ranks
are used, so the scores of BM25 and cosine similarity never need to be made
comparable. k = 60 is the value from the original paper.
"""

from collections.abc import Sequence
from uuid import UUID

RRF_K = 60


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
