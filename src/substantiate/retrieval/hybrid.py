"""Hybrid retrieval: keyword and dense first stages, rank fusion, then a reranker.

Each switch in `HybridConfig` removes one component, so the ablations in
`docs/results/retrieval.md` run the same code with one part off.

- keyword off: only the dense first stage.
- dense off: only the keyword first stage.
- fusion off: the two lists are interleaved by rank (dense first), with no rank
  weighting. That is the naive combination RRF is compared against.
- rerank off: the fused order is returned without the cross-encoder.

Each first stage returns `candidates` hits. The reranker reads only those
candidates, so its cost is bounded by `candidates` pairs per query.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from substantiate.retrieval.filters import Filters
from substantiate.retrieval.fusion import reciprocal_rank_fusion
from substantiate.retrieval.interfaces import Hit, Reranker, Retriever

Stage = Literal["keyword", "dense"]


@dataclass(frozen=True)
class HybridConfig:
    use_keyword: bool = True
    use_dense: bool = True
    use_fusion: bool = True
    use_rerank: bool = True
    candidates: int = 30  # top n per first stage, as in spike 28

    def __post_init__(self) -> None:
        if not (self.use_keyword or self.use_dense):
            raise ValueError("at least one first stage must be enabled")
        if self.candidates < 1:
            raise ValueError("candidates must be at least 1")


class HybridRetriever:
    name = "hybrid"

    def __init__(
        self,
        *,
        config: HybridConfig,
        keyword: Retriever | None = None,
        dense: Retriever | None = None,
        reranker: Reranker | None = None,
    ) -> None:
        if config.use_keyword and keyword is None:
            raise ValueError("keyword stage is enabled but no keyword retriever given")
        if config.use_dense and dense is None:
            raise ValueError("dense stage is enabled but no dense retriever given")
        if config.use_rerank and reranker is None:
            raise ValueError("rerank is enabled but no reranker given")
        self._config = config
        self._stages: Mapping[Stage, Retriever | None] = {
            "keyword": keyword,
            "dense": dense,
        }
        self._reranker = reranker

    def retrieve(self, query: str, filters: Filters, k: int) -> list[Hit]:
        if k < 1:
            raise ValueError("k must be at least 1")
        rankings = self._first_stages(query, filters)
        candidates = self._combine(rankings)[: self._config.candidates]
        if self._config.use_rerank and self._reranker is not None and candidates:
            return self._reranker.rerank(query, candidates, k)
        return candidates[:k]

    def _first_stages(self, query: str, filters: Filters) -> list[list[Hit]]:
        """Enabled stages in the order they are tried: dense first, then keyword."""
        rankings: list[list[Hit]] = []
        for stage in ("dense", "keyword"):
            retriever = self._stages[stage]
            if self._enabled(stage) and retriever is not None:
                rankings.append(
                    retriever.retrieve(query, filters, self._config.candidates)
                )
        return rankings

    def _enabled(self, stage: Stage) -> bool:
        if stage == "keyword":
            return self._config.use_keyword
        return self._config.use_dense

    def _combine(self, rankings: list[list[Hit]]) -> list[Hit]:
        if not rankings:
            return []
        if len(rankings) == 1:
            return list(rankings[0])
        if not self._config.use_fusion:
            return _interleave(rankings)
        content: dict[UUID, str] = {}
        for ranking in rankings:
            for hit in ranking:
                content.setdefault(hit.evidence_id, hit.content)
        fused = reciprocal_rank_fusion(
            [[hit.evidence_id for hit in ranking] for ranking in rankings]
        )
        return [
            Hit(evidence_id=evidence_id, content=content[evidence_id], score=score)
            for evidence_id, score in fused
        ]


def _interleave(rankings: list[list[Hit]]) -> list[Hit]:
    """Rank 1 of each list, then rank 2 of each, skipping repeats."""
    seen: set[UUID] = set()
    merged: list[Hit] = []
    depth = max(len(ranking) for ranking in rankings)
    for position in range(depth):
        for ranking in rankings:
            if position < len(ranking) and ranking[position].evidence_id not in seen:
                hit = ranking[position]
                seen.add(hit.evidence_id)
                merged.append(
                    Hit(
                        evidence_id=hit.evidence_id,
                        content=hit.content,
                        score=1.0 / (position + 1),
                    )
                )
    return merged
