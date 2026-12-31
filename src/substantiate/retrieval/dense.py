"""Dense retrieval: cosine nearest neighbours in pgvector (ADR 0005).

The filters are SQL clauses in the same query as the nearest-neighbour search.
They must mean what `Filters.matches` means; tests check that on the same rows.

Postgres chooses the plan. The source filters need a join, so on a small table
it sorts the filtered rows exactly. On a large table it may walk the HNSW index,
which is approximate. pgvector's iterative scan (default `strict_order` since
1.0) keeps that walk going until it has k rows, so a selective filter does not
return fewer than k.
"""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

import numpy as np
from sqlalchemy import ColumnElement, select
from sqlalchemy.orm import Session

from substantiate.retrieval.filters import Filters
from substantiate.retrieval.interfaces import Hit
from substantiate.storage.orm import EvidenceRow, SourceRow, evidence_visible_to


class QueryEmbedder(Protocol):
    def embed_query(self, text: str) -> list[float]: ...


def filter_clauses(filters: Filters) -> list[ColumnElement[bool]]:
    clauses: list[ColumnElement[bool]] = []
    if filters.published_from is not None:
        clauses.append(SourceRow.published_on >= filters.published_from)
    if filters.published_to is not None:
        clauses.append(SourceRow.published_on <= filters.published_to)
    if filters.source_types:
        clauses.append(
            SourceRow.source_type.in_([kind.value for kind in filters.source_types])
        )
    if filters.modalities:
        clauses.append(
            EvidenceRow.modality.in_([kind.value for kind in filters.modalities])
        )
    return clauses


class DenseRetriever:
    name = "dense"

    def __init__(
        self, session: Session, embedder: QueryEmbedder, scope: UUID | None = None
    ) -> None:
        # `scope` is the caller's session; None reads global passages only.
        self._session = session
        self._embedder = embedder
        self._scope = scope

    def retrieve(self, query: str, filters: Filters, k: int) -> list[Hit]:
        if k < 1:
            raise ValueError("k must be at least 1")
        vector = self._embedder.embed_query(query)
        distance = EvidenceRow.embedding.cosine_distance(vector).label("distance")
        statement = (
            select(EvidenceRow.id, EvidenceRow.content, distance)
            .join(SourceRow, SourceRow.id == EvidenceRow.source_id)
            .where(
                EvidenceRow.embedding.is_not(None),
                evidence_visible_to(self._scope),
                *filter_clauses(filters),
            )
            .order_by(distance)
            .limit(k)
        )
        return [
            Hit(
                evidence_id=row.id,
                content=row.content,
                # cosine_distance is 1 - cosine similarity.
                score=1.0 - float(row.distance),
            )
            for row in self._session.execute(statement)
        ]


class InMemoryDenseRetriever:
    """Cosine search over vectors held in memory (BEIR sanity runs, tests).

    Vectors are normalised once here. The embedder must produce vectors of one
    dimension; a mismatch is refused at construction.
    """

    name = "dense-memory"

    def __init__(
        self,
        items: Sequence[tuple[UUID, str, Sequence[float]]],
        embedder: QueryEmbedder,
    ) -> None:
        self._ids = [item[0] for item in items]
        self._texts = [item[1] for item in items]
        self._embedder = embedder
        if items:
            matrix = np.asarray([item[2] for item in items], dtype=np.float64)
            norms = np.linalg.norm(matrix, axis=1, keepdims=True)
            if np.any(norms == 0):
                raise ValueError("a stored vector has zero length")
            self._matrix = matrix / norms
        else:
            self._matrix = np.zeros((0, 0), dtype=np.float64)

    def retrieve(self, query: str, filters: Filters, k: int) -> list[Hit]:
        if k < 1:
            raise ValueError("k must be at least 1")
        if filters != Filters():
            # Its items carry no metadata, so a filter could not be applied. Refuse
            # rather than return unfiltered hits.
            raise ValueError("InMemoryDenseRetriever does not support filters")
        if not self._ids:
            return []
        vector = np.asarray(self._embedder.embed_query(query), dtype=np.float64)
        if vector.shape[0] != self._matrix.shape[1]:
            raise ValueError("query vector dimension does not match the index")
        norm = np.linalg.norm(vector)
        if norm == 0:
            raise ValueError("query vector has zero length")
        scores = self._matrix @ (vector / norm)
        order = np.argsort(-scores, kind="stable")[:k]
        return [
            Hit(
                evidence_id=self._ids[i], content=self._texts[i], score=float(scores[i])
            )
            for i in order
        ]
