"""Citation precision and recall, per answer statement and averaged.

A statement's citations are compared with the gold evidence for that statement.
Conventions, stated so the numbers can be read: no citations gives precision 0.0
unless there is also no gold evidence (then 1.0); no gold evidence gives recall 1.0.
"""

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Scores:
    precision: float
    recall: float


def citation_scores(cited: set[str], gold: set[str]) -> Scores:
    hits = len(cited & gold)
    empty_precision = 1.0 if not gold else 0.0
    precision = hits / len(cited) if cited else empty_precision
    recall = 1.0 if not gold else hits / len(gold)
    return Scores(precision=precision, recall=recall)


def mean_citation_scores(statements: Sequence[tuple[set[str], set[str]]]) -> Scores:
    """Average precision and recall over (cited, gold) pairs, one per statement."""
    if not statements:
        raise ValueError("at least one statement is required")
    scores = [citation_scores(cited, gold) for cited, gold in statements]
    return Scores(
        precision=sum(s.precision for s in scores) / len(scores),
        recall=sum(s.recall for s in scores) / len(scores),
    )
