"""Plain text, Markdown and HTML to elements.

The sniffer reports all three as "text", so this parser picks the format from the
filename extension. Other text formats (CSV, JSON) have their own parsers (2.7, 2.8).
"""

import re

from substantiate.domain.enums import Modality
from substantiate.ingestion.elements import Element, TableCell, render_table
from substantiate.ingestion.html_parser import decode_html, parse_html
from substantiate.ingestion.parsers.base import ParseError
from substantiate.ingestion.parsers.filing import (
    has_inline_xbrl,
    inline_xbrl_fact_elements,
)

_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")
_TABLE_SEPARATOR = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$")


class TextParser:
    kinds = frozenset({"text"})
    extensions = frozenset({".txt", ".md", ".html", ".htm"})

    def parse(self, data: bytes, filename: str) -> list[Element]:
        name = filename.lower()
        if name.endswith((".html", ".htm")):
            elements = parse_html(data)
            markup = decode_html(data, None)
            if has_inline_xbrl(markup):
                elements.extend(inline_xbrl_fact_elements(markup))
            return elements
        text = _decode(data)
        if name.endswith(".md"):
            return parse_markdown(text)
        if name.endswith(".txt"):
            return parse_plain(text)
        raise ParseError("text file type has no parser yet")


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ParseError("text file is not valid UTF-8") from error


def parse_plain(text: str) -> list[Element]:
    """One element per blank-line separated paragraph."""
    return [
        Element(text=block, modality=Modality.TEXT)
        for block in (b.strip() for b in re.split(r"\n\s*\n", text))
        if block
    ]


def parse_markdown(text: str) -> list[Element]:
    """Headings give the section path. Fenced blocks become code, pipe tables become
    tables, and other runs of lines become one text element each."""
    elements: list[Element] = []
    headings: list[tuple[int, str]] = []
    paragraph: list[str] = []
    fence: str | None = None
    code: list[str] = []
    lines = text.splitlines()

    def section() -> str | None:
        return " > ".join(title for _, title in headings) or None

    def flush() -> None:
        if paragraph:
            elements.append(
                Element(
                    text=" ".join(paragraph).strip(),
                    modality=Modality.TEXT,
                    section=section(),
                )
            )
            paragraph.clear()

    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        fenced = _FENCE.match(line)
        if fence is not None:
            if fenced and fenced.group(1) == fence:
                if code and any(line.strip() for line in code):
                    elements.append(
                        Element(
                            text="\n".join(code).strip("\n"),
                            modality=Modality.CODE,
                            section=section(),
                        )
                    )
                fence = None
                code.clear()
            else:
                code.append(line)
            continue
        if fenced:
            flush()
            fence = fenced.group(1)
            continue
        heading = _HEADING.match(line)
        if heading:
            flush()
            level = len(heading.group(1))
            while headings and headings[-1][0] >= level:
                headings.pop()
            headings.append((level, heading.group(2)))
            continue
        if line.lstrip().startswith("|"):
            flush()
            block = [line]
            while index < len(lines) and lines[index].lstrip().startswith("|"):
                block.append(lines[index])
                index += 1
            table = _table(block, section())
            if table.text:
                elements.append(table)
            continue
        if not line.strip():
            flush()
            continue
        paragraph.append(line.strip())
    flush()
    if fence is not None and code:  # unclosed fence: keep the code, do not drop it
        elements.append(
            Element(text="\n".join(code), modality=Modality.CODE, section=section())
        )
    return elements


def _table(block: list[str], section: str | None) -> Element:
    rows = [
        line.strip().strip("|").split("|")
        for line in block
        if not _TABLE_SEPARATOR.match(line.strip())
    ]
    cells = tuple(
        TableCell(row=r, col=c, text=cell.strip(), is_header=r == 0)
        for r, row in enumerate(rows)
        for c, cell in enumerate(row)
        if cell.strip()
    )
    return Element(
        text=render_table(cells),
        modality=Modality.TABLE,
        section=section,
        cells=cells,
    )
