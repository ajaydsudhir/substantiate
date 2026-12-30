"""PDF figures from Docling: a figure element with its caption, plus a PNG crop
of the figure region.

The searchable text is the caption only. A body paragraph near a chart is not
its caption: using it stored unrelated text as the chart's evidence. A figure
with no caption has empty text, and the vision path describes it instead.

The crop comes from rendering the page with pypdfium2 and cutting the box, not
from Docling's picture images, which the converter does not keep by default.
"""

import io
from dataclasses import dataclass

import pypdfium2 as pdfium
from docling_core.types.doc import (
    BoundingBox,
    DoclingDocument,
    PictureItem,
    SectionHeaderItem,
)

from substantiate.domain.enums import Modality
from substantiate.ingestion.elements import Element
from substantiate.ingestion.parsers.pdf import noise_headings

RENDER_SCALE = 2.0


@dataclass(frozen=True)
class Figure:
    element: Element
    image_png: bytes | None  # None when the crop could not be made


def _top_left(
    doc: DoclingDocument, page_no: int, bbox: BoundingBox
) -> tuple[float, float, float, float]:
    box = bbox.to_top_left_origin(page_height=doc.pages[page_no].size.height)
    return (float(box.l), float(box.t), float(box.r), float(box.b))


def _crop_png(
    pdf: pdfium.PdfDocument, page_no: int, box: tuple[float, float, float, float]
) -> bytes | None:
    page = pdf[page_no - 1]
    image = page.render(scale=RENDER_SCALE).to_pil()
    x0, y0, x1, y1 = (round(value * RENDER_SCALE) for value in box)
    crop = image.crop((max(0, x0), max(0, y0), x1, y1))
    if crop.width == 0 or crop.height == 0:
        return None
    buffer = io.BytesIO()
    crop.save(buffer, format="PNG")
    return buffer.getvalue()


def figure_elements(doc: DoclingDocument, body: bytes) -> list[Figure]:
    """Every picture in reading order. `body` is the PDF the document came from."""
    pdf = pdfium.PdfDocument(body)
    figures: list[Figure] = []
    headings: list[tuple[int, str]] = []
    noise = noise_headings(doc)
    for item, _level in doc.iterate_items():
        if isinstance(item, SectionHeaderItem):
            if " ".join(item.text.split()) in noise:
                continue
            headings = [h for h in headings if h[0] < item.level]
            headings.append((item.level, item.text.strip()))
            continue
        if not isinstance(item, PictureItem) or not item.prov:
            continue
        prov = item.prov[0]
        caption = " ".join(item.caption_text(doc).split())
        box = _top_left(doc, prov.page_no, prov.bbox)
        element = Element(
            text=caption,
            modality=Modality.FIGURE,
            section=" > ".join(h for _, h in headings) or None,
            page=prov.page_no,
            bbox=box,
        )
        figures.append(Figure(element, _crop_png(pdf, prov.page_no, box)))
    return figures
