"""Span-level citation matching (task 12.1). Fixtures only: no model, no dataset."""

import pytest

from substantiate.domain.spans import BoundingBox, CellSpan, PageBBoxSpan
from substantiate.evaluation.dataset import GoldEvidence
from substantiate.evaluation.span_adapter import (
    CitedPassage,
    matches,
    score_statement,
)


def _box(x0: float, y0: float, x1: float, y1: float) -> PageBBoxSpan:
    return PageBBoxSpan(page=3, bbox=BoundingBox(x0=x0, y0=y0, x1=x1, y1=y1))


def test_a_page_box_matches_a_gold_box_on_the_same_page() -> None:
    cited = CitedPassage(source_id="s1", text="Revenue 4.2", span=_box(10, 10, 110, 60))
    gold = GoldEvidence(source_id="s1", locator="3", bbox=(12.0, 11.0, 110.0, 58.0))

    assert matches(cited, gold)


def test_a_box_with_low_overlap_does_not_match() -> None:
    cited = CitedPassage(source_id="s1", text="x", span=_box(0, 0, 100, 100))
    gold = GoldEvidence(source_id="s1", locator="3", bbox=(90.0, 90.0, 200.0, 200.0))

    assert not matches(cited, gold)


def test_a_box_on_another_page_does_not_match() -> None:
    cited = CitedPassage(source_id="s1", text="x", span=_box(10, 10, 110, 60))
    gold = GoldEvidence(source_id="s1", locator="4", bbox=(10.0, 10.0, 110.0, 60.0))

    assert not matches(cited, gold)


def test_a_non_page_span_never_matches_a_gold_box() -> None:
    cited = CitedPassage(source_id="s1", text="x", span=CellSpan(ref="B2"))
    gold = GoldEvidence(source_id="s1", locator="3", bbox=(10.0, 10.0, 110.0, 60.0))

    assert not matches(cited, gold)


def test_gold_text_must_be_contained_in_the_cited_passage() -> None:
    gold = GoldEvidence(source_id="s1", text="Revenue  was\n4.2")

    assert matches(
        CitedPassage(source_id="s1", text="Q3 Revenue was 4.2 million"), gold
    )
    assert not matches(CitedPassage(source_id="s1", text="Q3 Revenue was 4.3"), gold)
    # Case counts, as it does in the quote check.
    assert not matches(CitedPassage(source_id="s1", text="q3 revenue was 4.2"), gold)


def test_a_different_source_never_matches() -> None:
    gold = GoldEvidence(source_id="s2", text="Revenue was 4.2")

    assert not matches(CitedPassage(source_id="s1", text="Revenue was 4.2"), gold)


def test_a_source_only_gold_item_matches_any_passage_of_that_source() -> None:
    gold = GoldEvidence(source_id="s1")

    assert matches(CitedPassage(source_id="s1", text="anything"), gold)


@pytest.mark.parametrize(
    ("cited", "gold", "precision", "recall"),
    [
        # Two cited, one matches; two gold, one found.
        (
            [
                CitedPassage(source_id="s1", text="a b"),
                CitedPassage(source_id="s9", text="a b"),
            ],
            [
                GoldEvidence(source_id="s1", text="a b"),
                GoldEvidence(source_id="s2", text="c"),
            ],
            0.5,
            0.5,
        ),
        # No citations against gold: precision 0, recall 0.
        ([], [GoldEvidence(source_id="s1", text="a")], 0.0, 0.0),
        # No gold and no citations: both conventions give 1.0.
        ([], [], 1.0, 1.0),
    ],
)
def test_score_statement_uses_the_same_conventions_as_citation_scores(
    cited: list[CitedPassage],
    gold: list[GoldEvidence],
    precision: float,
    recall: float,
) -> None:
    scores = score_statement(cited, gold)

    assert scores.precision == pytest.approx(precision)
    assert scores.recall == pytest.approx(recall)
