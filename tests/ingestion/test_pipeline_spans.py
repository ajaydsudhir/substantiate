"""The span recorded for each place, derived from what its element knows."""

from substantiate.domain.enums import Modality
from substantiate.domain.spans import CellSpan, LineSpan, PageBBoxSpan
from substantiate.ingestion.chunker import Unit
from substantiate.ingestion.elements import Element
from substantiate.ingestion.pipeline import _span


def _unit(*, bbox: tuple[float, float, float, float] | None, page: int | None) -> Unit:
    return Unit(
        text="x",
        modality=Modality.TEXT,
        element_index=0,
        page=page,
        section="",
        bbox=bbox,
    )


def test_a_boxed_page_place_gets_a_page_bbox_span() -> None:
    unit = _unit(bbox=(1, 2, 30, 40), page=3)
    span = _span(unit, [Element(text="x", modality=Modality.TEXT)])
    assert span == PageBBoxSpan(page=3, bbox={"x0": 1, "y0": 2, "x1": 30, "y1": 40})


def test_a_spreadsheet_row_gets_a_cell_span() -> None:
    element = Element(text="x", modality=Modality.TABLE, cell_range="A2:C2")
    assert _span(_unit(bbox=None, page=None), [element]) == CellSpan(ref="A2:C2")


def test_a_code_block_gets_a_line_span() -> None:
    element = Element(text="x", modality=Modality.CODE, line_range=(3, 5))
    assert _span(_unit(bbox=None, page=None), [element]) == LineSpan(start=3, end=5)


def test_a_place_with_nothing_known_gets_no_span() -> None:
    element = Element(text="x", modality=Modality.TEXT)
    assert _span(_unit(bbox=None, page=None), [element]) is None


def test_a_degenerate_box_is_dropped_not_stored() -> None:
    element = Element(text="x", modality=Modality.TEXT)
    assert _span(_unit(bbox=(5, 5, 1, 1), page=2), [element]) is None


def test_a_malformed_cell_reference_is_dropped_not_stored() -> None:
    element = Element(text="x", modality=Modality.TABLE, cell_range="zz")
    assert _span(_unit(bbox=None, page=None), [element]) is None
