from collections.abc import Callable

import pytest

pytest.importorskip("docling", reason="needs the ml dependency group")

from substantiate.domain.enums import Modality  # noqa: E402
from substantiate.ingestion.parsers.pdf_document import (  # noqa: E402
    DoclingParser,
    PdfParser,
    parse_pdf,
    render_pages,
)

ROWS = [["Model", "Score"], ["Alpha", "0.71"]]


def table_page() -> str:
    ops = []
    for r, row in enumerate(ROWS):
        for c, cell in enumerate(row):
            ops.append(f"BT /F1 12 Tf {72 + c * 150} {680 - r * 30} Td ({cell}) Tj ET")
    for r in range(3):
        y = 690 - r * 30
        ops.append(f"66 {y} m {66 + 2 * 150} {y} l S")
    for c in range(3):
        x = 66 + c * 150
        ops.append(f"{x} 690 m {x} {680 - 2 * 30 + 10} l S")
    return "\n".join(ops)


def test_cell_parent_points_at_its_table_in_the_combined_list(
    make_pdf_streams: Callable[[list[str]], bytes],
) -> None:
    body = make_pdf_streams(
        ["BT /F1 12 Tf 72 740 Td (Introduction paragraph here.) Tj ET\n" + table_page()]
    )

    parsed = parse_pdf(body)

    table_index = next(
        i
        for i, e in enumerate(parsed.elements)
        if e.modality is Modality.TABLE and e.parent is None
    )
    cells = [e for e in parsed.elements if e.parent is not None]
    assert cells
    assert {e.parent for e in cells} == {table_index}
    assert parsed.elements[table_index].text.startswith("Model | Score")


def test_page_routes_follow_the_parsed_elements(
    make_pdf: Callable[[list[list[str]]], bytes],
) -> None:
    body = make_pdf([["Revenue grew."], []])

    parsed = parse_pdf(body)

    assert parsed.page_count == 2
    assert parsed.routes.text_pages == (1,)
    assert parsed.routes.image_only_pages == (2,)


def test_render_gives_one_png_per_page(
    make_pdf: Callable[[list[list[str]]], bytes],
) -> None:
    body = make_pdf([["One."], ["Two."], []])

    pages = render_pages(body)

    assert len(pages) == 3
    assert all(page.startswith(b"\x89PNG\r\n\x1a\n") for page in pages)


def test_docling_parser_meets_the_pdf_parser_protocol(
    make_pdf: Callable[[list[list[str]]], bytes],
) -> None:
    parser: PdfParser = DoclingParser()
    body = make_pdf([["Revenue grew."], []])

    parsed = parser.parse(body, "fixture.pdf")

    assert parsed.page_count == 2
    assert parsed.routes.image_only_pages == (2,)
    assert any("Revenue grew." in e.text for e in parsed.elements)
