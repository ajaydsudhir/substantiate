import io
from collections.abc import Callable

import pytest

pytest.importorskip("docling", reason="needs the ml dependency group")

from docling_core.types.doc import DoclingDocument  # noqa: E402
from PIL import Image  # noqa: E402

from substantiate.domain.enums import Modality  # noqa: E402
from substantiate.ingestion.parsers.pdf import convert_pdf  # noqa: E402
from substantiate.ingestion.parsers.pdf_figures import figure_elements  # noqa: E402

IMAGE_W, IMAGE_H = 40, 30


def pdf_with_figure() -> bytes:
    """One page: a caption, then a 200 x 150 point red image at (72, 500)."""
    raw = bytes([220, 30, 30]) * (IMAGE_W * IMAGE_H)
    content = (
        b"BT /F1 12 Tf 72 720 Td (Throughput by model, Figure 1.) Tj ET\n"
        b"q 200 0 0 150 72 500 cm /Im1 Do Q"
    )
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 6 0 R "
        b"/Resources << /Font << /F1 5 0 R >> /XObject << /Im1 4 0 R >> >> >>",
        (
            f"<< /Type /XObject /Subtype /Image /Width {IMAGE_W} /Height {IMAGE_H} "
            f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Length {len(raw)} >>\n"
            "stream\n"
        ).encode()
        + raw
        + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(out)


@pytest.fixture
def figure_doc() -> DoclingDocument:
    return convert_pdf(pdf_with_figure())


def test_figure_has_page_and_bbox(figure_doc: DoclingDocument) -> None:
    figures = figure_elements(figure_doc, pdf_with_figure())

    assert len(figures) == 1
    element = figures[0].element
    assert element.modality is Modality.FIGURE
    assert element.page == 1
    assert element.bbox is not None
    x0, y0, x1, y1 = element.bbox
    assert x1 - x0 == pytest.approx(200, abs=3)
    assert y1 - y0 == pytest.approx(150, abs=3)
    assert 0 < y0 < 300  # the image sits in the upper half of the page


def test_crop_is_a_png_of_the_figure_region(figure_doc: DoclingDocument) -> None:
    figures = figure_elements(figure_doc, pdf_with_figure())

    png = figures[0].image_png
    assert png is not None
    image = Image.open(io.BytesIO(png))
    assert image.format == "PNG"
    assert image.width == pytest.approx(400, abs=6)  # render scale 2
    assert image.height == pytest.approx(300, abs=6)
    pixel = image.getpixel((image.width // 2, image.height // 2))
    assert isinstance(pixel, tuple)
    assert pixel[0] > 180  # red


def test_page_without_pictures_gives_no_figures(
    make_pdf: Callable[[list[list[str]]], bytes],
) -> None:
    body = make_pdf([["Only text here."]])

    assert figure_elements(convert_pdf(body), body) == []


def test_nearby_text_from_an_earlier_page_is_not_used(
    make_pdf_streams: Callable[[list[str]], bytes],
) -> None:
    body = make_pdf_streams(
        [
            "BT /F1 12 Tf 72 720 Td (Sentence on page one.) Tj ET",
            "0 0 1 rg 100 100 200 200 re f",  # a drawn graphic, no text
        ]
    )

    figures = figure_elements(convert_pdf(body), body)

    assert all("page one" not in f.element.text for f in figures)
    assert all(f.element.page == 2 for f in figures)


def test_body_paragraph_is_not_used_as_figure_text(
    make_pdf_streams: Callable[[list[str]], bytes],
) -> None:
    """A body paragraph above an uncaptioned chart is not the chart's text."""
    body = make_pdf_streams(
        [
            "BT /F1 12 Tf 72 720 Td (Body sentence about other things.) Tj ET"
            " 0 0 1 rg 100 400 200 150 re f",  # a drawn graphic, no caption
        ]
    )

    figures = figure_elements(convert_pdf(body), body)

    assert len(figures) == 1
    assert figures[0].element.text == ""
