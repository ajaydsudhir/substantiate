"""HTML to elements: paragraphs, headings as section paths, code blocks and tables.

Standard library only (`html.parser`). Scripts, styles and noscript blocks are
dropped. Nested tables are flattened into their outer cell's text.
"""

from html.parser import HTMLParser

from substantiate.domain.enums import Modality
from substantiate.ingestion.elements import Element, TableCell, render_table

HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
BLOCK_END = {
    "p",
    "li",
    "blockquote",
    "dd",
    "dt",
    "figcaption",
    "div",
    "section",
    "article",
}
SKIPPED = {"script", "style", "noscript"}


def decode_html(body: bytes, charset: str | None) -> str:
    """Decode with the declared charset. Undecodable bytes become U+FFFD.

    An unknown charset name falls back to UTF-8 rather than failing the page.
    """
    try:
        return body.decode(charset or "utf-8", errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


class _Collector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.elements: list[Element] = []
        self._headings: list[tuple[int, str]] = []
        self._heading_level: int | None = None
        self._heading_text: list[str] = []
        self._paragraph: list[str] = []
        self._skip_depth = 0
        self._pre_depth = 0
        self._code: list[str] = []
        self._table_depth = 0
        self._cells: list[TableCell] = []
        self._row = 0
        self._col = 0
        self._cell_text: list[str] = []
        self._in_cell = False
        self._cell_is_header = False
        self._in_caption = False
        self._caption_text: list[str] = []
        self._caption = ""

    def _section(self) -> str | None:
        return " > ".join(text for _, text in self._headings) or None

    def _flush_paragraph(self) -> None:
        text = " ".join("".join(self._paragraph).split())
        if text and self._table_depth == 0:
            self.elements.append(Element(text, Modality.TEXT, section=self._section()))
        self._paragraph = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in SKIPPED:
            self._skip_depth += 1
        elif self._skip_depth:
            return
        elif tag in HEADINGS:
            self._flush_paragraph()
            self._heading_level = HEADINGS[tag]
            self._heading_text = []
        elif tag == "br":
            self.handle_data("\n" if self._pre_depth else " ")
        elif tag in BLOCK_END:
            # Text before a new block must not run into it ("Hello<p>World").
            self._flush_paragraph()
        elif tag == "pre":
            self._flush_paragraph()
            self._pre_depth += 1
        elif tag == "table":
            if self._table_depth == 0:
                self._flush_paragraph()
                self._cells = []
                self._row = 0
                self._caption = ""
            self._table_depth += 1
        elif tag == "caption" and self._table_depth == 1:
            self._in_caption = True
            self._caption_text = []
        elif tag == "tr" and self._table_depth == 1:
            self._col = 0
        elif tag in {"td", "th"} and self._table_depth == 1:
            self._in_cell = True
            self._cell_is_header = tag == "th"
            self._cell_text = []

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIPPED:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth:
            return
        if tag in HEADINGS and self._heading_level is not None:
            text = " ".join("".join(self._heading_text).split())
            self._headings = [h for h in self._headings if h[0] < self._heading_level]
            if text:
                self._headings.append((self._heading_level, text))
            self._heading_level = None
        elif tag == "pre" and self._pre_depth:
            self._pre_depth -= 1
            code = "".join(self._code).strip("\n")
            self._code = []
            if code:
                self.elements.append(
                    Element(code, Modality.CODE, section=self._section())
                )
        elif tag == "table" and self._table_depth:
            self._table_depth -= 1
            if self._table_depth == 0 and self._cells:
                cells = tuple(self._cells)
                text = render_table(cells)
                if self._caption:
                    text = f"{self._caption}\n{text}"
                self.elements.append(
                    Element(
                        text,
                        Modality.TABLE,
                        section=self._section(),
                        cells=cells,
                    )
                )
                self._cells = []
        elif tag == "caption" and self._in_caption:
            self._caption = " ".join("".join(self._caption_text).split())
            self._in_caption = False
        elif tag == "tr" and self._table_depth == 1:
            self._row += 1
        elif tag in {"td", "th"} and self._table_depth == 1 and self._in_cell:
            text = " ".join("".join(self._cell_text).split())
            self._cells.append(
                TableCell(self._row, self._col, text, self._cell_is_header)
            )
            self._col += 1
            self._in_cell = False
        elif tag in BLOCK_END:
            self._flush_paragraph()

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if self._heading_level is not None:
            self._heading_text.append(data)
        elif self._pre_depth:
            self._code.append(data)
        elif self._in_cell:
            self._cell_text.append(data)
        elif self._in_caption:
            self._caption_text.append(data)
        elif self._table_depth == 0:
            self._paragraph.append(data)

    def close(self) -> None:
        super().close()
        self._flush_paragraph()


def parse_html(body: bytes, charset: str | None = None) -> list[Element]:
    """Elements in document order. An empty page gives an empty list."""
    collector = _Collector()
    collector.feed(decode_html(body, charset))
    collector.close()
    return collector.elements
