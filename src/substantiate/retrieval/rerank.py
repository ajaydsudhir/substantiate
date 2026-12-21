"""Cross-encoder reranking with BAAI/bge-reranker-v2-m3 (ADR 0005).

A cross-encoder reads the query and one candidate together, so it scores more
accurately than the first stage but costs one model pass per pair. The ranking
rule lives in `ScoringReranker` and needs no model; `CrossEncoderScorer` loads
the model and needs the optional `ml` group (sentence-transformers, PyTorch).
"""

import time
from collections.abc import Sequence
from typing import Protocol

import structlog

from substantiate.retrieval.interfaces import Hit

RERANKER_MODEL = "BAAI/bge-reranker-v2-m3"
MAX_LENGTH = 512  # as in spike 28
BATCH_SIZE = 32

log = structlog.get_logger()


class PairScorer(Protocol):
    def score(self, pairs: Sequence[tuple[str, str]]) -> list[float]: ...


class ScoringReranker:
    name = "cross-encoder"

    def __init__(self, scorer: PairScorer) -> None:
        self._scorer = scorer

    def rerank(self, query: str, candidates: Sequence[Hit], k: int) -> list[Hit]:
        if k < 1:
            raise ValueError("k must be at least 1")
        if not candidates:
            return []
        pairs = [(query, candidate.content) for candidate in candidates]
        started = time.perf_counter()
        scores = self._scorer.score(pairs)
        seconds = time.perf_counter() - started
        if len(scores) != len(candidates):
            raise ValueError(
                f"scorer returned {len(scores)} scores for {len(candidates)} pairs"
            )
        log.info("rerank_done", pairs=len(pairs), seconds=round(seconds, 3))
        ranked = sorted(
            zip(candidates, scores, strict=True),
            key=lambda pair: pair[1],
            reverse=True,
        )
        return [
            Hit(evidence_id=candidate.evidence_id, content=candidate.content, score=s)
            for candidate, s in ranked[:k]
        ]


class CrossEncoderScorer:
    """bge-reranker-v2-m3 through sentence-transformers, fp16 on CUDA."""

    def __init__(self, *, device: str = "cuda", batch_size: int = BATCH_SIZE) -> None:
        import torch
        from sentence_transformers import CrossEncoder

        kwargs = {"torch_dtype": torch.float16} if device == "cuda" else {}
        self._model = CrossEncoder(
            RERANKER_MODEL,
            device=device,
            max_length=MAX_LENGTH,
            model_kwargs=kwargs,
        )
        self._batch_size = batch_size

    def score(self, pairs: Sequence[tuple[str, str]]) -> list[float]:
        raw = self._model.predict(
            list(pairs), batch_size=self._batch_size, show_progress_bar=False
        )
        return [float(value) for value in raw]
