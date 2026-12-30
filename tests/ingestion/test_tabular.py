"""CSV, TSV and XLSX parsers. Workbooks are built in memory, not stored as binaries."""

import io

import pytest
from openpyxl import Workbook

from substantiate.domain.enums import Modality
from substantiate.ingestion.parsers import tabular
from substantiate.ingestion.parsers.base import ParseError
from substantiate.ingestion.parsers.registry import ParserRegistry
from substantiate.ingestion.parsers.tabular import CsvParser, XlsxParser, column_letter


def _xlsx(sheets: dict[str, list[list[object]]]) -> bytes:
    workbook = Workbook()
    workbook.remove(workbook.active)  # type: ignore[arg-type]
    for title, rows in sheets.items():
        sheet = workbook.create_sheet(title)
        for row in rows:
            sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def test_csv_row_keeps_header_pairs_and_cell_range() -> None:
    data = b"Year,Revenue,Region\n2024,120,East\n2025,,West\n"
    elements = CsvParser().parse(data, "sales.csv")

    assert [e.text for e in elements] == [
        "Year: 2024; Revenue: 120; Region: East",
        "Year: 2025; Region: West",
    ]
    assert [e.cell_range for e in elements] == ["A2:C2", "A3:C3"]
    assert all(e.modality is Modality.TABLE for e in elements)


def test_tsv_uses_tab_and_skips_blank_rows() -> None:
    data = b"a\tb\n\n1\t2\n"
    elements = CsvParser().parse(data, "data.tsv")

    assert [e.text for e in elements] == ["a: 1; b: 2"]
    assert elements[0].cell_range == "A3:B3"


def test_csv_must_be_utf8() -> None:
    with pytest.raises(ParseError):
        CsvParser().parse(b"name\n\xff\xfe", "bad.csv")


def test_xlsx_rows_carry_sheet_and_their_true_row_number() -> None:
    data = _xlsx(
        {
            "Income": [["Year", "Revenue"], [2024, 120.5]],
            "Costs": [[None, None], ["Year", "Cost"], [2024, 90]],
        }
    )
    elements = XlsxParser().parse(data, "book.xlsx")

    assert [(e.section, e.text, e.cell_range) for e in elements] == [
        ("Income", "Year: 2024; Revenue: 120.5", "A2:B2"),
        ("Costs", "Year: 2024; Cost: 90", "A3:B3"),
    ]


def test_xlsx_refuses_a_workbook_over_the_row_limit(monkeypatch) -> None:
    monkeypatch.setattr(tabular, "MAX_ROWS", 3)
    data = _xlsx({"Big": [["a"], ["1"], ["2"], ["3"]]})

    with pytest.raises(ParseError, match="more than 3 rows"):
        XlsxParser().parse(data, "big.xlsx")


def test_xlsx_rejects_a_non_xlsx_name() -> None:
    with pytest.raises(ParseError):
        XlsxParser().parse(_xlsx({"A": [["x"]]}), "book.docx")


def test_registry_routes_csv_and_xlsx_by_kind_and_extension() -> None:
    registry = ParserRegistry([CsvParser(), XlsxParser()])

    csv_elements = registry.parse("text", b"a,b\n1,2\n", "t.csv")
    xlsx_elements = registry.parse("ooxml", _xlsx({"S": [["a"], ["1"]]}), "t.xlsx")

    assert csv_elements[0].text == "a: 1; b: 2"
    assert xlsx_elements[0].section == "S"


@pytest.mark.parametrize(
    ("index", "letters"),
    [(0, "A"), (25, "Z"), (26, "AA"), (51, "AZ"), (701, "ZZ"), (702, "AAA")],
)
def test_column_letters(index: int, letters: str) -> None:
    assert column_letter(index) == letters
