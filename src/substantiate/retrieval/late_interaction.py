"""Late-interaction (MaxSim) retrieval over multi-vector page embeddings.

Each page is a matrix of patch vectors, and each query is a matrix of token vectors.
The score of a page is MaxSim: for each query token, its best dot product with any
page patch, summed over the query tokens. The encoder returns unit-length vectors, so
each dot product is a cosine.

Optional first stage: one mean-pooled vector per page keeps the `candidates` best
pages by cosine, and MaxSim scores only those. With `rerank=False`, the pooled cosine
is the score, which measures how well the first stage alone ranks pages.

Filters are accepted to match the Retriever protocol and are not applied: the visual
index holds only the pages it was built from.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from uuid import UUID

import numpy as np

from substantiate.retrieval.filters import Filters
from substantiate.retrieval.interfaces import Hit


@dataclass(frozen=True)
class PageVectors:
    evidence_id: UUID
    patches: np.ndarray  # (patches, dimension), unit-length rows


def maxsim(query: np.ndarray, patches: np.ndarray) -> float:
    sims = query.astype(np.float32) @ patches.astype(np.float32).T
    return float(sims.max(axis=1).sum())


def _pooled(vectors: np.ndarray) -> np.ndarray:
    mean = vectors.astype(np.float32).mean(axis=0)
    return mean / np.linalg.norm(mean)


class LateInteractionRetriever:
    name = "late-interaction"

    def __init__(
        self,
        pages: Sequence[PageVectors],
        *,
        encode_query: Callable[[str], np.ndarray],
        candidates: int | None = None,
        rerank: bool = True,
    ) -> None:
        if not pages:
            raise ValueError("no pages to search")
        if not rerank and candidates is None:
            raise ValueError("mean-pool only ranking needs candidates")
        self._pages = list(pages)
        self._encode = encode_query
        self._candidates = candidates
        self._rerank = rerank
        self._pooled_matrix = (
            np.stack([_pooled(page.patches) for page in self._pages])
            if candidates is not None
            else None
        )

    def retrieve(self, query: str, filters: Filters, k: int) -> list[Hit]:
        tokens = self._encode(query)
        if self._candidates is None:
            scored = [
                (maxsim(tokens, page.patches), page.evidence_id) for page in self._pages
            ]
        else:
            pooled_query = _pooled(tokens)
            cosines = self._pooled_matrix @ pooled_query
            count = min(self._candidates, len(self._pages))
            chosen = np.argsort(-cosines)[:count]
            if self._rerank:
                scored = [
                    (maxsim(tokens, self._pages[i].patches), self._pages[i].evidence_id)
                    for i in chosen
                ]
            else:
                scored = [
                    (float(cosines[i]), self._pages[i].evidence_id) for i in chosen
                ]
        scored.sort(key=lambda item: -item[0])
        return [
            Hit(evidence_id=evidence_id, content="", score=score)
            for score, evidence_id in scored[:k]
        ]


class MaxSimReranker:
    """Reranker for a first stage: MaxSim over the candidates' page patch vectors.

    A candidate without patch vectors is an error, not a silent drop: the first stage
    and the visual index must cover the same pages.
    """

    name = "maxsim-rerank"

    def __init__(
        self,
        patches: dict[UUID, np.ndarray],
        *,
        encode_query: Callable[[str], np.ndarray],
    ) -> None:
        self._patches = patches
        self._encode = encode_query

    def rerank(self, query: str, candidates: Sequence[Hit], k: int) -> list[Hit]:
        if k < 1:
            raise ValueError("k must be at least 1")
        tokens = self._encode(query)
        scored = [
            (
                maxsim(tokens, self._patches[candidate.evidence_id]),
                candidate.evidence_id,
            )
            for candidate in candidates
        ]
        scored.sort(key=lambda item: -item[0])
        return [
            Hit(evidence_id=evidence_id, content="", score=score)
            for score, evidence_id in scored[:k]
        ]
