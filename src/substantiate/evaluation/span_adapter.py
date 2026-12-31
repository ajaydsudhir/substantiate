"""Span-level citation matching: is a cited passage the same place as a gold item?

A cited passage matches a gold evidence item when every check the gold item gives holds:
- same source (`source_id`);
- a gold bbox needs a page_bbox span on the gold page (the locator, when it is a page
  number) with IoU >= IOU_THRESHOLD; other span kinds never match a box;
- gold text must appear in the cited passage text after whitespace normalisation, the
  same rule the quote check and content hash use. Case still counts.
A gold item with none of these checks matches on its source alone.

Scores use the conventions of `citation.citation_scores`, so the numbers are comparable.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from substantiate.domain.evidence import normalise_text
from substantiate.domain.spans import PageBBoxSpan, Span
from substantiate.evaluation.bbox import iou
from substantiate.evaluation.citation import Scores
from substantiate.evaluation.dataset import GoldEvidence

IOU_THRESHOLD = 0.5


@dataclass(frozen=True)
class CitedPassage:
    source_id: str
    text: str
    span: Span | None = None


def matches(cited: CitedPassage, gold: GoldEvidence) -> bool:
    if cited.source_id != gold.source_id:
        return False
    if gold.bbox is not None and not _same_region(cited.span, gold):
        return False
    if gold.text is not None:
        return normalise_text(gold.text) in normalise_text(cited.text)
    return True


def _same_region(span: Span | None, gold: GoldEvidence) -> bool:
    if not isinstance(span, PageBBoxSpan) or gold.bbox is None:
        return False
    if (
        gold.locator is not None
        and gold.locator.isdigit()
        and int(gold.locator) != span.page
    ):
        return False
    box = span.bbox
    return iou((box.x0, box.y0, box.x1, box.y1), gold.bbox) >= IOU_THRESHOLD


def score_statement(
    cited: Sequence[CitedPassage], gold: Sequence[GoldEvidence]
) -> Scores:
    """Precision: share of cited passages that match some gold item. Recall: share of
    gold items that some cited passage matches."""
    cited_hits = sum(1 for c in cited if any(matches(c, g) for g in gold))
    gold_hits = sum(1 for g in gold if any(matches(c, g) for c in cited))
    empty_precision = 1.0 if not gold else 0.0
    precision = cited_hits / len(cited) if cited else empty_precision
    recall = 1.0 if not gold else gold_hits / len(gold)
    return Scores(precision=precision, recall=recall)
