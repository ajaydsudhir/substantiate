from collections.abc import Callable

import pytest

pytest.importorskip("docling", reason="needs the ml dependency group")

from substantiate.domain.enums import Modality  # noqa: E402
from substantiate.ingestion.parsers.pdf import (  # noqa: E402
    PdfParseError,
    convert_pdf,
    text_elements,
)


@pytest.fixture
def text_pdf(make_pdf: Callable[[list[list[str]]], bytes]) -> bytes:
    return make_pdf([["Revenue grew by 12 percent.", "Costs were flat."]])


def test_text_lines_come_out_as_text_elements_on_page_one(text_pdf: bytes) -> None:
    elements = text_elements(convert_pdf(text_pdf))

    texts = [e.text for e in elements]
    assert any("Revenue grew by 12 percent." in t for t in texts)
    assert all(e.page == 1 for e in elements)
    assert all(e.modality is Modality.TEXT for e in elements)


def test_bbox_uses_top_left_origin(text_pdf: bytes) -> None:
    elements = text_elements(convert_pdf(text_pdf))

    first = elements[0]
    assert first.bbox is not None
    x0, y0, x1, y1 = first.bbox
    # The first line is set 72 points below the top of a 792-point page.
    assert 0 < y0 < 120
    assert y0 < y1
    assert 0 <= x0 < x1 <= 612


def test_corrupt_bytes_raise_parse_error() -> None:
    with pytest.raises(PdfParseError):
        convert_pdf(b"%PDF-1.4\nthis is not a pdf")


def test_factory_builds_a_pdf_that_docling_reads(
    make_pdf: Callable[[list[list[str]]], bytes],
) -> None:
    elements = text_elements(convert_pdf(make_pdf([["Hello world."]])))

    assert any("Hello world." in e.text for e in elements)
