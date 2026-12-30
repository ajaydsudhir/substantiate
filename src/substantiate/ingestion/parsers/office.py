"""DOCX and PPTX to elements: paragraphs, tables, slide text, speaker notes, charts.

Both formats are OOXML zip archives, so the sniffer reports them as one kind and this
parser picks the format from the filename extension. XLSX is handled by the
spreadsheet parser (task 2.7).
"""

import io
import re
from collections.abc import Iterable

from docx import Document
from docx.table import Table as DocxTable
from docx.text.paragraph import Paragraph as DocxParagraph
from pptx import Presentation
from pptx.chart.chart import Chart
from pptx.shapes.autoshape import Shape
from pptx.shapes.base import BaseShape
from pptx.shapes.graphfrm import GraphicFrame
from pptx.shapes.group import GroupShape
from pptx.table import Table as PptxTable

from substantiate.domain.enums import Modality
from substantiate.ingestion.elements import Element, TableCell, render_table
from substantiate.ingestion.parsers.base import ParseError

_HEADING_STYLE = re.compile(r"^(?:Heading|Title)\s*(\d*)$")


class OfficeParser:
    kinds = frozenset({"ooxml"})
    extensions = frozenset({".docx", ".pptx"})

    def parse(self, data: bytes, filename: str) -> list[Element]:
        name = filename.lower()
        if name.endswith(".docx"):
            return _parse_docx(data)
        if name.endswith(".pptx"):
            return _parse_pptx(data)
        raise ParseError("office file is not a .docx or .pptx")


def _parse_docx(data: bytes) -> list[Element]:
    document = Document(io.BytesIO(data))
    elements: list[Element] = []
    headings: list[tuple[int, str]] = []  # (level, title), outermost first
    for block in document.iter_inner_content():
        if isinstance(block, DocxParagraph):
            level = _heading_level(block.style.name if block.style else "")
            if level is not None:
                while headings and headings[-1][0] >= level:
                    headings.pop()
                headings.append((level, block.text.strip()))
                continue
            text = block.text.strip()
            if text:
                elements.append(
                    Element(text=text, modality=Modality.TEXT, section=_path(headings))
                )
        elif isinstance(block, DocxTable):
            cells = _docx_cells(block)
            text = render_table(cells)
            if text:
                elements.append(
                    Element(
                        text=text,
                        modality=Modality.TABLE,
                        section=_path(headings),
                        cells=cells,
                    )
                )
    return elements


def _heading_level(style_name: str) -> int | None:
    match = _HEADING_STYLE.match(style_name.strip())
    if match is None:
        return None
    return int(match.group(1)) if match.group(1) else 1


def _docx_cells(table: DocxTable) -> tuple[TableCell, ...]:
    cells: list[TableCell] = []
    for row_index, row in enumerate(table.rows):
        for col_index, cell in enumerate(row.cells):
            text = cell.text.strip()
            if text:
                cells.append(
                    TableCell(
                        row=row_index,
                        col=col_index,
                        text=text,
                        is_header=row_index == 0,
                    )
                )
    return tuple(cells)


def _path(headings: Iterable[tuple[int, str]]) -> str | None:
    titles = [title for _, title in headings if title]
    return " > ".join(titles) or None


def _parse_pptx(data: bytes) -> list[Element]:
    presentation = Presentation(io.BytesIO(data))
    elements: list[Element] = []
    for number, slide in enumerate(presentation.slides, start=1):
        section = f"Slide {number}"
        for shape in _walk(slide.shapes):
            elements.extend(_shape_elements(shape, number, section))
        if slide.has_notes_slide:
            frame = slide.notes_slide.notes_text_frame
            notes = frame.text.strip() if frame is not None else ""
            if notes:
                elements.append(
                    Element(
                        text=notes,
                        modality=Modality.TEXT,
                        section=f"{section} > Notes",
                        page=number,
                    )
                )
    return elements


def _walk(shapes: Iterable[BaseShape]) -> Iterable[BaseShape]:
    """Shapes in reading order, with the members of group shapes inline."""
    for shape in shapes:
        if isinstance(shape, GroupShape):
            yield from _walk(shape.shapes)
        else:
            yield shape


def _shape_elements(shape: BaseShape, number: int, section: str) -> list[Element]:
    if isinstance(shape, GraphicFrame) and shape.has_table:
        cells = _pptx_cells(shape.table)
        text = render_table(cells)
        if not text:
            return []
        return [
            Element(
                text=text,
                modality=Modality.TABLE,
                section=section,
                page=number,
                cells=cells,
            )
        ]
    if isinstance(shape, GraphicFrame) and shape.has_chart:
        text = _chart_text(shape.chart)
        if not text:
            return []
        return [
            Element(text=text, modality=Modality.CHART, section=section, page=number)
        ]
    if isinstance(shape, Shape) and shape.has_text_frame:
        text = shape.text_frame.text.strip()
        if text:
            return [
                Element(text=text, modality=Modality.TEXT, section=section, page=number)
            ]
    return []


def _pptx_cells(table: PptxTable) -> tuple[TableCell, ...]:
    cells: list[TableCell] = []
    for row_index, row in enumerate(table.rows):
        for col_index, cell in enumerate(row.cells):
            text = cell.text.strip()
            if text:
                cells.append(
                    TableCell(
                        row=row_index,
                        col=col_index,
                        text=text,
                        is_header=row_index == 0,
                    )
                )
    return tuple(cells)


def _chart_text(chart: Chart) -> str:
    """Chart title, categories, then one line per series with its values."""
    lines: list[str] = []
    if chart.has_title:
        title = chart.chart_title.text_frame.text.strip()
        if title:
            lines.append(title)
    plots = chart.plots
    categories = [str(c) for c in plots[0].categories] if len(plots) else []
    if categories:
        lines.append("categories: " + ", ".join(categories))
    for series in chart.series:
        values = ", ".join("" if v is None else str(v) for v in series.values)
        lines.append(f"{series.name}: {values}")
    return "\n".join(lines)
