"""Keyword retrieval: BM25 with bm25s, in the application process (ADR 0005).

The tokenizer, stopword list and Porter stemmer match the benchmark tokenizer
(ADR 0005), so the first-stage benchmark numbers apply here. The index is held in memory
and built from the evidence passed in; it does not scale past the benchmark
subsets (ADR 0005, drop conditions).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import cast
from uuid import UUID

import bm25s
import numpy as np
import Stemmer  # ty: ignore[import-not-found]  # compiled module, ships no stubs

from substantiate.domain.enums import Modality, SourceType
from substantiate.retrieval.filters import Filters
from substantiate.retrieval.interfaces import Hit


@dataclass(frozen=True)
class IndexedEvidence:
    evidence_id: UUID
    content: str
    source_type: SourceType
    published_on: date | None
    modality: Modality


class Bm25Retriever:
    name = "bm25"

    def __init__(self, items: Sequence[IndexedEvidence]) -> None:
        self._items = tuple(items)
        self._stemmer = Stemmer.Stemmer("english")
        self._index = bm25s.BM25()
        if self._items:
            tokens = bm25s.tokenize(
                [item.content for item in self._items],
                stopwords="en",
                stemmer=self._stemmer,
                show_progress=False,
            )
            self._index.index(tokens, show_progress=False)

    def retrieve(self, query: str, filters: Filters, k: int) -> list[Hit]:
        if k < 1:
            raise ValueError("k must be at least 1")
        if not self._items:
            return []
        # bm25s types tokenize() as a union of token strings and ids; with
        # return_ids=False it returns token strings, as the spike relies on.
        tokenized = cast(
            list[list[str]],
            bm25s.tokenize(
                query,
                stopwords="en",
                stemmer=self._stemmer,
                return_ids=False,
                show_progress=False,
            ),
        )
        query_tokens = tokenized[0]
        if not query_tokens:
            # A query of stopwords only has no terms to score. bm25s raises on
            # an empty token list, so this is answered here.
            return []
        scores = np.asarray(self._index.get_scores(query_tokens), dtype=np.float64)
        allowed = np.array(
            [
                filters.matches(
                    source_type=item.source_type,
                    published_on=item.published_on,
                    modality=item.modality,
                )
                for item in self._items
            ],
            dtype=bool,
        )
        scores = np.where(allowed, scores, 0.0)
        # Only documents with a positive score share a query term; the rest are
        # not hits, however high k is set.
        order = np.argsort(-scores, kind="stable")[:k]
        return [
            Hit(
                evidence_id=self._items[index].evidence_id,
                content=self._items[index].content,
                score=float(scores[index]),
            )
            for index in order
            if scores[index] > 0.0
        ]
