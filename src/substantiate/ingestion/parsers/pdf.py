"""PDF to text elements with Docling, the parser chosen in ADR 0006.

Docling is in the optional `ml` dependency group, so this module is imported
only where that group is installed. CI does not install it; its tests skip.

Coordinates: Docling reports bounding boxes with the origin at the bottom-left
of the page. Elements here use the top-left origin of `BoundingBox`, in PDF
points, so they match the page images stored by commit 103.
"""

import functools
import re
from collections import defaultdict
from io import BytesIO

from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
from docling.datamodel.base_models import DocumentStream, InputFormat
from docling.datamodel.object_detection_engine_options import (
    OnnxRuntimeObjectDetectionEngineOptions,
)
from docling.datamodel.pipeline_options import (
    LayoutObjectDetectionOptions,
    PdfPipelineOptions,
)
from docling.datamodel.stage_model_specs import OBJECT_DETECTION_LAYOUT_HERON
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling.exceptions import ConversionError
from docling_core.types.doc import (
    CodeItem,
    DoclingDocument,
    SectionHeaderItem,
    TextItem,
)

from substantiate.domain.enums import Modality
from substantiate.ingestion.elements import Element
from substantiate.ingestion.parsers.base import ParseError


class PdfParseError(ParseError):
    """The PDF could not be converted: corrupt, encrypted or unsupported."""


@functools.cache
def _converter() -> DocumentConverter:
    # Building the converter loads the layout models, so it is built once.
    # The layout model runs on ONNX Runtime. The Transformers build of the same
    # RT-DETR checkpoint reported missing weights and failed with "Cannot copy out
    # of meta tensor" under transformers 5 (the version the ml group locks).
    # CPU on purpose. With CUDA, Docling's table model ran half-precision weights on
    # float input and every table failed (FloatTensor vs HalfTensor). The layout model
    # is ONNX on CPU too.
    options = PdfPipelineOptions(
        accelerator_options=AcceleratorOptions(device=AcceleratorDevice.CPU),
        layout_options=LayoutObjectDetectionOptions(
            model_spec=OBJECT_DETECTION_LAYOUT_HERON.model_spec,
            engine_options=OnnxRuntimeObjectDetectionEngineOptions(),
        ),
    )
    return DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
    )


def convert_pdf(body: bytes, name: str = "document.pdf") -> DoclingDocument:
    """Run Docling on PDF bytes. Raises PdfParseError on failure."""
    source = DocumentStream(name=name, stream=BytesIO(body))
    try:
        result = _converter().convert(source)
    except ConversionError as error:
        raise PdfParseError(str(error)) from error
    return result.document


def _top_left(
    doc: DoclingDocument, item: TextItem
) -> tuple[int, tuple[float, float, float, float]]:
    prov = item.prov[0]
    page = doc.pages[prov.page_no]
    box = prov.bbox.to_top_left_origin(page_height=page.size.height)
    return prov.page_no, (float(box.l), float(box.t), float(box.r), float(box.b))


TOP_MARGIN_FRACTION = 0.15  # a heading this high on the page can be a running header
_NUMBER_ONLY = re.compile(r"[\d\s.,%()\-\u2013\u2212]+")


def _heading_text(item: SectionHeaderItem) -> str:
    return " ".join(item.text.split())


def noise_headings(doc: DoclingDocument) -> frozenset[str]:
    """Heading texts that are not section names.

    Two kinds are dropped: number-only headings (a table cell such as `2009`
    misread as a heading) and running headers, a heading that sits in the top
    margin of at least two pages (a letterhead). Other headings repeated in the
    body, such as "Business segments" on two pages, are kept.
    """
    top_pages: dict[str, set[int]] = defaultdict(set)
    numeric: set[str] = set()
    for item, _level in doc.iterate_items():
        if not isinstance(item, SectionHeaderItem) or not item.prov:
            continue
        text = _heading_text(item)
        if _NUMBER_ONLY.fullmatch(text):
            numeric.add(text)
        page, (_x0, top, _x1, _y1) = _top_left(doc, item)
        if top < TOP_MARGIN_FRACTION * doc.pages[page].size.height:
            top_pages[text].add(page)
    running = {text for text, pages in top_pages.items() if len(pages) >= 2}
    return frozenset(numeric | running)


def text_elements(doc: DoclingDocument) -> list[Element]:
    """Paragraphs, list items and code in reading order, with section and page.

    Section headers set the section path and are not elements themselves.
    Tables and pictures are handled by their own modules.
    """
    elements: list[Element] = []
    headings: list[tuple[int, str]] = []
    noise = noise_headings(doc)
    for item, _level in doc.iterate_items():
        if isinstance(item, SectionHeaderItem):
            if _heading_text(item) in noise:
                continue
            headings = [h for h in headings if h[0] < item.level]
            headings.append((item.level, item.text.strip()))
            continue
        if not isinstance(item, TextItem) or not item.prov:
            continue
        text = " ".join(item.text.split())
        if not text:
            continue
        page, box = _top_left(doc, item)
        modality = Modality.CODE if isinstance(item, CodeItem) else Modality.TEXT
        elements.append(
            Element(
                text=item.text.strip("\n") if modality is Modality.CODE else text,
                modality=modality,
                section=" > ".join(h for _, h in headings) or None,
                page=page,
                bbox=box,
            )
        )
    return elements
