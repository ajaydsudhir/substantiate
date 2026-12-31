from collections.abc import Callable

import pytest

pytest.importorskip("docling", reason="needs the ml dependency group")

from docling_core.types.doc import DoclingDocument  # noqa: E402

from substantiate.domain.enums import Modality  # noqa: E402
from substantiate.ingestion.parsers.pdf import convert_pdf  # noqa: E402
from substantiate.ingestion.parsers.pdf_tables import table_elements  # noqa: E402

ROWS = [["Model", "Score", "Year"], ["Alpha", "0.71", "2023"], ["Beta", "0.64", "2024"]]


def grid_page() -> str:
    """Text cells on a ruled 3 x 3 grid, as a PDF content stream."""
    ops = []
    for r, row in enumerate(ROWS):
        for c, cell in enumerate(row):
            ops.append(f"BT /F1 12 Tf {72 + c * 150} {680 - r * 30} Td ({cell}) Tj ET")
    for r in range(4):
        y = 690 - r * 30
        ops.append(f"66 {y} m {66 + 3 * 150} {y} l S")
    for c in range(4):
        x = 66 + c * 150
        ops.append(f"{x} 690 m {x} {680 - 3 * 30 + 10} l S")
    return "\n".join(ops)


@pytest.fixture
def table_doc(make_pdf_streams: Callable[[list[str]], bytes]) -> DoclingDocument:
    return convert_pdf(make_pdf_streams([grid_page()]))


def test_table_gives_one_table_element_with_rendered_text(
    table_doc: DoclingDocument,
) -> None:
    tables = [e for e in table_elements(table_doc) if e.parent is None]

    assert len(tables) == 1
    assert tables[0].modality is Modality.TABLE
    assert (
        tables[0].text
        == "Model | Score | Year\nAlpha | 0.71 | 2023\nBeta | 0.64 | 2024"
    )
    assert tables[0].page == 1


def test_every_cell_links_back_to_its_table(table_doc: DoclingDocument) -> None:
    elements = table_elements(table_doc)
    table_index = next(i for i, e in enumerate(elements) if e.parent is None)
    children = [e for e in elements if e.parent is not None]

    assert len(children) == 9
    assert {e.parent for e in children} == {table_index}


def test_data_cell_text_carries_its_column_header(table_doc: DoclingDocument) -> None:
    elements = table_elements(table_doc)
    texts = {e.text for e in elements if e.parent is not None}

    assert "Score: 0.71" in texts
    assert "Year: 2024" in texts
    assert "Model: Alpha" in texts
    assert "Score" in texts  # the header cell itself keeps its own text


def test_cell_text_and_position_are_kept(table_doc: DoclingDocument) -> None:
    elements = table_elements(table_doc)
    score = next(e for e in elements if e.text == "Score: 0.71")

    assert score.parent == 0
    assert score.bbox is not None
    x0, y0, x1, y1 = score.bbox
    assert x0 > 150  # second column
    assert y0 < y1 < 200  # second row, top-left origin


def test_table_structure_keeps_row_and_column_positions(
    table_doc: DoclingDocument,
) -> None:
    table = next(e for e in table_elements(table_doc) if e.parent is None)

    positions = {(c.row, c.col): c.text for c in table.cells}
    assert positions[(1, 1)] == "0.71"
    assert positions[(2, 2)] == "2024"


def test_page_without_a_table_gives_no_table_elements(
    make_pdf_streams: Callable[[list[str]], bytes],
) -> None:
    body = make_pdf_streams(["BT /F1 12 Tf 72 700 Td (Just a sentence.) Tj ET"])

    assert table_elements(convert_pdf(body)) == []
