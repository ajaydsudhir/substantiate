"""Numeric claim check: every number in a claim must appear in the table cells.

Pure rule, no model. A claim's number matches a cell number when the cell,
rounded to the claim's own precision, equals it: "91" matches a cell "91.2",
but "91.2" does not match "91.6". Thousands separators are read as separators
only in groups of three ("1,234" is 1234; "2, 3" is two numbers). Unicode minus
signs are not handled; a negative number must use ASCII "-".
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

_NUMBER = re.compile(r"-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")


def numbers_in(text: str) -> list[Decimal]:
    """Every number in the text, in reading order, with commas removed."""
    return [Decimal(m.group().replace(",", "")) for m in _NUMBER.finditer(text)]


def _precision(value: Decimal) -> Decimal:
    """The unit of the last written digit: 91 -> 1, 91.20 -> 0.01."""
    exponent = value.as_tuple().exponent
    if not isinstance(exponent, int):
        raise ValueError(f"{value} is not a finite number")
    return Decimal(1).scaleb(exponent)


def _rounded_to(value: Decimal, precision: Decimal) -> Decimal:
    """Round a cell value to the precision of a claim number, e.g. 1 or 0.01."""
    return value.quantize(precision, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class NumericCheck:
    claim_numbers: tuple[Decimal, ...]
    unmatched: tuple[Decimal, ...]

    @property
    def applicable(self) -> bool:
        """False when the claim has no number to check."""
        return bool(self.claim_numbers)

    @property
    def supported(self) -> bool:
        """True only when the claim has numbers and each one matches a cell."""
        return self.applicable and not self.unmatched


def check_numbers(claim_text: str, table_cells: Iterable[str]) -> NumericCheck:
    cell_numbers = [n for cell in table_cells for n in numbers_in(cell)]
    claim_numbers = numbers_in(claim_text)
    unmatched: list[Decimal] = []
    for number in claim_numbers:
        precision = _precision(number)
        if not any(_rounded_to(cell, precision) == number for cell in cell_numbers):
            unmatched.append(number)
    return NumericCheck(
        claim_numbers=tuple(claim_numbers),
        unmatched=tuple(unmatched),
    )
