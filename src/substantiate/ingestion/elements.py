"""Parser output shared by every format: elements with their locations.

A parser returns a flat list of `Element`. A child element (a table cell, for
example) names its parent by list index, so the list stays plain data. The
pipeline turns each element into an evidence row.
"""

from dataclasses import dataclass, field

from substantiate.domain.enums import Modality


@dataclass(frozen=True)
class TableCell:
    row: int
    col: int
    text: str
    is_header: bool = False


@dataclass(frozen=True)
class Element:
    text: str
    modality: Modality
    section: str | None = None  # heading path, e.g. "Results > Table 2"
    page: int | None = None  # 1-based, for paged documents
    bbox: tuple[float, float, float, float] | None = None  # x0, y0, x1, y1
    parent: int | None = None  # index of the parent element in the same list
    cells: tuple[TableCell, ...] = field(default=())  # tables only
    image_path: str | None = None  # page or crop image, relative to the page store
    cell_range: str | None = None  # spreadsheet rows, A1 notation, e.g. "A2:C2"
    line_range: tuple[int, int] | None = None  # code: 1-based, inclusive


def render_table(cells: tuple[TableCell, ...]) -> str:
    """Plain text rendering of a table: one line per row, cells joined by " | "."""
    if not cells:
        return ""
    rows: dict[int, dict[int, str]] = {}
    for cell in cells:
        rows.setdefault(cell.row, {})[cell.col] = cell.text
    lines = []
    for row in sorted(rows):
        columns = rows[row]
        width = max(columns) + 1
        lines.append(" | ".join(columns.get(col, "") for col in range(width)))
    return "\n".join(lines)
