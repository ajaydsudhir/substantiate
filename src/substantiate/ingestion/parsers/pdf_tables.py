"""PDF tables from Docling: one table element with its cells, and a child per cell.

The table element carries the structured cells and a plain-text rendering. Each
non-empty cell also becomes its own element whose `parent` is the table's index
in the returned list, so a claim about one number can point at that cell and
the table it sits in. The pipeline turns `parent` into `parent_element_id`.
"""

from docling_core.types.doc import (
    BoundingBox,
    DoclingDocument,
    SectionHeaderItem,
    TableItem,
)

from substantiate.domain.enums import Modality
from substantiate.ingestion.elements import Element, TableCell, render_table
from substantiate.ingestion.parsers.pdf import noise_headings


def _top_left(
    doc: DoclingDocument, page_no: int, bbox: BoundingBox | None
) -> tuple[float, float, float, float] | None:
    if bbox is None:
        return None
    box = bbox.to_top_left_origin(page_height=doc.pages[page_no].size.height)
    return (float(box.l), float(box.t), float(box.r), float(box.b))


def table_elements(doc: DoclingDocument) -> list[Element]:
    """Table elements in reading order; each is followed by its cell elements."""
    elements: list[Element] = []
    headings: list[tuple[int, str]] = []
    noise = noise_headings(doc)
    for item, _level in doc.iterate_items():
        if isinstance(item, SectionHeaderItem):
            if " ".join(item.text.split()) in noise:
                continue
            headings = [h for h in headings if h[0] < item.level]
            headings.append((item.level, item.text.strip()))
            continue
        if not isinstance(item, TableItem) or not item.prov:
            continue
        kept = [cell for cell in item.data.table_cells if cell.text.strip()]
        if not kept:
            continue
        cells = tuple(
            TableCell(
                row=cell.start_row_offset_idx,
                col=cell.start_col_offset_idx,
                text=" ".join(cell.text.split()),
                is_header=bool(cell.column_header or cell.row_header),
            )
            for cell in kept
        )
        prov = item.prov[0]
        section = " > ".join(h for _, h in headings) or None
        table_index = len(elements)
        elements.append(
            Element(
                text=render_table(cells),
                modality=Modality.TABLE,
                section=section,
                page=prov.page_no,
                bbox=_top_left(doc, prov.page_no, prov.bbox),
                cells=cells,
            )
        )
        for cell, source in zip(cells, kept, strict=True):
            elements.append(
                Element(
                    text=cell.text,
                    modality=Modality.TABLE,
                    section=section,
                    page=prov.page_no,
                    bbox=_top_left(doc, prov.page_no, source.bbox),
                    parent=table_index,
                )
            )
    return elements
