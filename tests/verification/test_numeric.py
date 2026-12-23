from decimal import Decimal

import pytest

from substantiate.verification.numeric import check_numbers, numbers_in

# A fixture table as cell texts, the way a table extractor would return them.
CELLS = ["Model", "Accuracy", "FinQA", "91.2", "1,234", "Baseline", "78.0 ± 0.5"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("accuracy is 91.2%", ["91.2"]),
        ("1,234 items", ["1234"]),
        ("2, 3 and 4", ["2", "3", "4"]),
        ("a drop of -3.5 points", ["-3.5"]),
        ("no numbers here", []),
    ],
)
def test_numbers_in_reads_separators_and_signs(text: str, expected: list[str]) -> None:
    assert numbers_in(text) == [Decimal(x) for x in expected]


def test_exact_number_in_a_cell_is_supported() -> None:
    result = check_numbers("The model reaches 91.2 percent.", CELLS)
    assert result.supported
    assert result.unmatched == ()


def test_number_is_matched_at_the_claims_own_precision() -> None:
    # 91 is 91.2 rounded to whole numbers; it matches.
    assert check_numbers("about 91 percent", CELLS).supported


def test_rounding_uses_half_up_not_truncation() -> None:
    # The cell 91.2 rounds to 91 at whole-number precision, so 92 does not match.
    result = check_numbers("about 92 percent", CELLS)
    assert not result.supported
    assert result.unmatched == (Decimal("92"),)


def test_claim_with_more_precision_than_the_cell_does_not_match() -> None:
    result = check_numbers("91.27 percent", CELLS)
    assert result.unmatched == (Decimal("91.27"),)


def test_thousands_separator_matches_cell_value() -> None:
    assert check_numbers("there were 1234 runs", CELLS).supported


def test_number_inside_a_cell_with_other_text_is_found() -> None:
    assert check_numbers("the baseline is 78.0", CELLS).supported


def test_one_missing_number_makes_the_claim_unsupported() -> None:
    result = check_numbers("91.2 percent, not 50 percent", CELLS)
    assert not result.supported
    assert result.unmatched == (Decimal("50"),)


def test_claim_without_numbers_is_not_applicable() -> None:
    result = check_numbers("The model is open source.", CELLS)
    assert not result.applicable
    assert not result.supported
