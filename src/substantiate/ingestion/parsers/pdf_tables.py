"""PDF tables from Docling: one table element with its cells, and a child per cell.

The table element carries the structured cells and a plain-text rendering. Each
non-empty cell also becomes its own element whose `parent` is the table's index
in the returned list, so a claim about one number can point at that cell and
the table it sits in. The pipeline turns `parent` into `parent_element_id`.
A data cell's text starts with its column header ("Score: 0.71"), as tabular rows do.
"""

from docling_core.types.doc import (
    BoundingBox,
    DoclingDocument,
    SectionHeaderItem,
    TableItem,
)
from docling_core.types.doc import TableCell as TableCellItem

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


def _header_cells(cells: list[TableCellItem]) -> list[TableCellItem]:
    """Cells that name columns: Docling's column-header flags, or else the first row.

    Docling sets no flags on a plain ruled grid, so the first row is the fallback.
    A table without a header row gets its first row used as headers. That is a guess."""
    flagged = [cell for cell in cells if cell.column_header]
    return flagged or [cell for cell in cells if cell.start_row_offset_idx == 0]


def _column_headers(header_cells: list[TableCellItem]) -> dict[int, str]:
    """Header text per column: the topmost header cell in each column."""
    topmost: dict[int, tuple[int, str]] = {}
    for cell in header_cells:
        col, row = cell.start_col_offset_idx, cell.start_row_offset_idx
        if col not in topmost or row < topmost[col][0]:
            topmost[col] = (row, " ".join(cell.text.split()))
    return {col: text for col, (_, text) in topmost.items()}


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
        header_cells = _header_cells(kept)
        headers = _column_headers(header_cells)
        header_rows = {cell.start_row_offset_idx for cell in header_cells}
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
            label = None if cell.row in header_rows else headers.get(cell.col)
            elements.append(
                Element(
                    text=f"{label}: {cell.text}" if label else cell.text,
                    modality=Modality.TABLE,
                    section=section,
                    page=prov.page_no,
                    bbox=_top_left(doc, prov.page_no, source.bbox),
                    parent=table_index,
                )
            )
    return elements
