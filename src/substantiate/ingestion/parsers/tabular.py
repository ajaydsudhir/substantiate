"""CSV, TSV and XLSX to elements: one element per data row.

Each row element keeps its header names, its sheet (in `section`) and its cell range
(in `cell_range`, A1 notation), so an answer can point at the exact cells. The first
non-empty row of a sheet is the header. Header-only and blank rows give no element.
"""

import csv
import io
from collections.abc import Iterable, Iterator
from string import ascii_uppercase

from openpyxl import load_workbook

from substantiate.domain.enums import Modality
from substantiate.ingestion.elements import Element, TableCell
from substantiate.ingestion.parsers.base import ParseError

# A spreadsheet larger than this is refused before it is read in full.
MAX_ROWS = 100_000


class CsvParser:
    kinds = frozenset({"text"})
    extensions = frozenset({".csv", ".tsv"})

    def parse(self, data: bytes, filename: str) -> list[Element]:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise ParseError("spreadsheet text is not valid UTF-8") from error
        delimiter = "\t" if filename.lower().endswith(".tsv") else ","
        rows = csv.reader(io.StringIO(text), delimiter=delimiter)
        return _rows_to_elements(_limited(rows), section=None, first_row=1)


class XlsxParser:
    kinds = frozenset({"ooxml"})
    extensions = frozenset({".xlsx"})

    def parse(self, data: bytes, filename: str) -> list[Element]:
        if not filename.lower().endswith(".xlsx"):
            raise ParseError("office file is not a .xlsx")
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        try:
            elements: list[Element] = []
            total = 0
            for sheet in workbook.worksheets:
                values = [
                    ["" if v is None else str(v) for v in row]
                    for row in sheet.iter_rows(values_only=True)
                ]
                total += len(values)
                if total > MAX_ROWS:
                    raise ParseError(f"spreadsheet has more than {MAX_ROWS} rows")
                elements.extend(
                    _rows_to_elements(iter(values), section=sheet.title, first_row=1)
                )
            return elements
        finally:
            workbook.close()


def _limited(rows: Iterable[list[str]]) -> Iterator[list[str]]:
    for count, row in enumerate(rows, start=1):
        if count > MAX_ROWS:
            raise ParseError(f"spreadsheet has more than {MAX_ROWS} rows")
        yield row


def _rows_to_elements(
    rows: Iterator[list[str]], *, section: str | None, first_row: int
) -> list[Element]:
    """Turn rows into elements. The first non-empty row is the header."""
    header: list[str] | None = None
    elements: list[Element] = []
    for offset, row in enumerate(rows):
        number = first_row + offset
        values = [v.strip() for v in row]
        if not any(values):
            continue
        if header is None:
            header = values
            continue
        pairs = [
            f"{name or column_letter(col)}: {value}"
            for col, (name, value) in enumerate(
                zip(_padded(header, len(values)), values, strict=False)
            )
            if value
        ]
        if not pairs:
            continue
        last_col = max(col for col, v in enumerate(values) if v)
        cells = tuple(
            TableCell(row=number - 1, col=col, text=value, is_header=False)
            for col, value in enumerate(values)
            if value
        )
        elements.append(
            Element(
                text="; ".join(pairs),
                modality=Modality.TABLE,
                section=section,
                cells=cells,
                cell_range=f"A{number}:{column_letter(last_col)}{number}",
            )
        )
    return elements


def _padded(header: list[str], width: int) -> list[str]:
    return header + [""] * max(0, width - len(header))


def column_letter(index: int) -> str:
    """0-based column index to A1 letters: 0 -> A, 25 -> Z, 26 -> AA."""
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = ascii_uppercase[remainder] + letters
    return letters
