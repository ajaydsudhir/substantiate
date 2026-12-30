"""DOCX, PPTX, HTML, Markdown and TXT parsers. Office fixtures are built in memory."""

import io

import pytest
from docx import Document
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

from substantiate.domain.enums import Modality
from substantiate.ingestion.parsers.base import ParseError
from substantiate.ingestion.parsers.office import OfficeParser
from substantiate.ingestion.parsers.text import TextParser, parse_markdown


def _bytes(save) -> bytes:
    buffer = io.BytesIO()
    save(buffer)
    return buffer.getvalue()


def _docx() -> bytes:
    document = Document()
    document.add_heading("Results", level=1)
    document.add_paragraph("Revenue grew 12 percent.")
    document.add_heading("Table 2", level=2)
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Year"
    table.cell(0, 1).text = "Revenue"
    table.cell(1, 0).text = "2024"
    table.cell(1, 1).text = "120"
    document.add_paragraph("Closing note.")
    return _bytes(document.save)


def _pptx() -> bytes:
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[5])
    slide.shapes.title.text = "Quarterly summary"
    table = slide.shapes.add_table(2, 2, Inches(1), Inches(2), Inches(4), Inches(1))
    table.table.cell(0, 0).text = "Region"
    table.table.cell(0, 1).text = "Sales"
    table.table.cell(1, 0).text = "East"
    table.table.cell(1, 1).text = "19"
    chart_data = CategoryChartData()
    chart_data.categories = ["Q1", "Q2"]
    chart_data.add_series("Revenue", (1.5, 2.5))
    slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED,
        Inches(1),
        Inches(3),
        Inches(4),
        Inches(3),
        chart_data,
    )
    slide.notes_slide.notes_text_frame.text = "Mention the East region."
    return _bytes(presentation.save)


def test_docx_keeps_order_sections_and_table_cells() -> None:
    elements = OfficeParser().parse(_docx(), "report.docx")

    assert [e.text for e in elements] == [
        "Revenue grew 12 percent.",
        "Year | Revenue\n2024 | 120",
        "Closing note.",
    ]
    assert elements[0].section == "Results"
    assert elements[1].modality is Modality.TABLE
    assert elements[1].section == "Results > Table 2"
    assert {(c.row, c.col, c.is_header) for c in elements[1].cells} >= {(0, 0, True)}


def test_pptx_gives_slide_pages_tables_charts_and_notes() -> None:
    elements = OfficeParser().parse(_pptx(), "deck.pptx")

    by_modality = {e.modality: e for e in elements}
    assert by_modality[Modality.TABLE].page == 1
    assert by_modality[Modality.TABLE].text == "Region | Sales\nEast | 19"
    assert by_modality[Modality.CHART].text.splitlines()[-2:] == [
        "categories: Q1, Q2",
        "Revenue: 1.5, 2.5",
    ]
    notes = [e for e in elements if e.section == "Slide 1 > Notes"]
    assert [n.text for n in notes] == ["Mention the East region."]


def test_office_rejects_unknown_ooxml_extension() -> None:
    with pytest.raises(ParseError):
        OfficeParser().parse(_docx(), "sheet.xlsx")


def test_office_bad_bytes_surface_as_parse_error_through_registry() -> None:
    from substantiate.ingestion.parsers.registry import ParserRegistry

    registry = ParserRegistry([OfficeParser()])
    with pytest.raises(ParseError):
        registry.parse("ooxml", b"not a zip", "broken.docx")


def test_markdown_headings_code_tables_and_paragraphs() -> None:
    text = (
        "# Guide\n"
        "Intro line one\n"
        "continues here.\n\n"
        "## Setup\n"
        "```python\n"
        "x = 1\n"
        "```\n"
        "| a | b |\n"
        "|---|---|\n"
        "| 1 | 2 |\n"
    )
    elements = parse_markdown(text)

    assert [(e.modality, e.text) for e in elements] == [
        (Modality.TEXT, "Intro line one continues here."),
        (Modality.CODE, "x = 1"),
        (Modality.TABLE, "a | b\n1 | 2"),
    ]
    assert elements[0].section == "Guide"
    assert elements[1].section == "Guide > Setup"
    assert elements[2].section == "Guide > Setup"


def test_markdown_unclosed_fence_keeps_code() -> None:
    elements = parse_markdown("```\nprint(1)\n")
    assert [(e.modality, e.text) for e in elements] == [(Modality.CODE, "print(1)")]


def test_text_routes_by_extension() -> None:
    parser = TextParser()
    html = parser.parse(b"<h1>Title</h1><p>Body text.</p>", "page.html")
    assert [(e.text, e.section) for e in html] == [("Body text.", "Title")]
    plain = parser.parse(b"A first para.\n\nSecond.", "notes.txt")
    assert [e.text for e in plain] == ["A first para.", "Second."]
    md = parser.parse(b"# Hi\nbody", "doc.md")
    assert md[0].section == "Hi"


def test_text_rejects_invalid_utf8_and_unknown_extension() -> None:
    parser = TextParser()
    with pytest.raises(ParseError):
        parser.parse(b"\xff\xfe\x00bad", "notes.txt")
    with pytest.raises(ParseError):
        parser.parse(b"a,b\n1,2", "data.csv")
