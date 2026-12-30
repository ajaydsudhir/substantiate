"""Quote check: accepted only when the quote is in the text its span covers."""

import pytest

from substantiate.domain.spans import CellSpan, CharSpan, LineSpan
from substantiate.verification.quote import check_quote

SOURCE = (
    "Revenue rose 12 percent in Q3.\nCosts fell 4 percent.\n\nAlpha beta. Gamma delta."
)


def test_exact_quote_inside_its_span_is_accepted() -> None:
    span = CharSpan(start=0, end=len("Revenue rose 12 percent in Q3."))
    result = check_quote("Revenue rose 12 percent in Q3.", span, SOURCE)
    assert result.accepted
    assert result.reason == "quote found in its span"


@pytest.mark.parametrize(
    "quote",
    [
        "Revenue rose\n12 percent",
        "Revenue   rose 12\tpercent",
        "  Revenue rose 12 percent in Q3.  ",
    ],
)
def test_whitespace_differences_are_accepted(quote: str) -> None:
    span = CharSpan(start=0, end=len("Revenue rose 12 percent in Q3."))
    assert check_quote(quote, span, SOURCE).accepted


def test_an_altered_digit_is_rejected() -> None:
    span = CharSpan(start=0, end=len("Revenue rose 12 percent in Q3."))
    result = check_quote("Revenue rose 21 percent", span, SOURCE)
    assert not result.accepted
    assert result.reason == "quote not found in its span"


def test_altered_punctuation_is_rejected() -> None:
    span = CharSpan(start=0, end=len("Revenue rose 12 percent in Q3."))
    assert not check_quote("Revenue rose 12 percent,", span, SOURCE).accepted


def test_a_changed_word_case_is_rejected() -> None:
    span = CharSpan(start=0, end=len("Revenue rose 12 percent in Q3."))
    assert not check_quote("revenue rose 12 percent", span, SOURCE).accepted


def test_text_missing_from_the_source_is_rejected() -> None:
    span = CharSpan(start=0, end=len(SOURCE))
    assert not check_quote("Margins doubled", span, SOURCE).accepted


def test_quote_present_in_the_source_but_outside_its_span_is_rejected() -> None:
    start = SOURCE.index("Alpha")
    span = CharSpan(start=start, end=start + len("Alpha beta."))
    result = check_quote("Gamma delta.", span, SOURCE)
    assert not result.accepted
    assert result.reason == "quote not found in its span"


def test_empty_or_whitespace_quote_is_rejected() -> None:
    span = CharSpan(start=0, end=10)
    assert check_quote("   \n", span, SOURCE).reason == "empty quote"


def test_a_span_past_the_source_end_is_rejected() -> None:
    span = CharSpan(start=0, end=len(SOURCE) + 50)
    result = check_quote("Alpha beta.", span, SOURCE)
    assert not result.accepted
    assert result.reason == "span runs past the source text"


def test_a_line_span_accepts_a_quote_across_its_lines() -> None:
    span = LineSpan(start=1, end=2)
    assert check_quote("12 percent in Q3. Costs fell 4", span, SOURCE).accepted


def test_a_line_span_rejects_a_quote_from_a_line_it_does_not_cover() -> None:
    span = LineSpan(start=1, end=1)
    assert not check_quote("Costs fell 4 percent", span, SOURCE).accepted


def test_cell_spans_are_refused_not_trusted() -> None:
    result = check_quote("12", CellSpan(ref="B7"), SOURCE)
    assert not result.accepted
    assert result.reason == "cells spans cannot be checked here"
