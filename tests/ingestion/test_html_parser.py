from substantiate.domain.enums import Modality
from substantiate.ingestion.elements import TableCell, render_table
from substantiate.ingestion.html_parser import parse_html

PAGE = b"""<html><head><style>p {color: red}</style></head><body>
<h1>Results</h1>
<p>The model   scored
 well.</p>
<h2>Table 2</h2>
<table>
  <tr><th>Model</th><th>Score</th></tr>
  <tr><td>A</td><td>0.71</td></tr>
</table>
<pre>def f():
    return 1</pre>
<script>var hidden = 1;</script>
</body></html>"""


def test_paragraph_keeps_text_and_collapses_whitespace() -> None:
    elements = parse_html(PAGE)

    paragraph = next(e for e in elements if e.modality is Modality.TEXT)
    assert paragraph.text == "The model scored well."
    assert paragraph.section == "Results"


def test_headings_build_a_section_path_for_later_elements() -> None:
    elements = parse_html(PAGE)

    table = next(e for e in elements if e.modality is Modality.TABLE)
    assert table.section == "Results > Table 2"


def test_table_gives_cells_with_positions_and_header_flags() -> None:
    table = next(e for e in parse_html(PAGE) if e.modality is Modality.TABLE)

    assert [(c.row, c.col, c.text, c.is_header) for c in table.cells] == [
        (0, 0, "Model", True),
        (0, 1, "Score", True),
        (1, 0, "A", False),
        (1, 1, "0.71", False),
    ]
    assert table.text == "Model | Score\nA | 0.71"


def test_code_block_keeps_its_indentation() -> None:
    code = next(e for e in parse_html(PAGE) if e.modality is Modality.CODE)

    assert code.text == "def f():\n    return 1"


def test_script_and_style_text_is_dropped() -> None:
    texts = " ".join(e.text for e in parse_html(PAGE))

    assert "hidden" not in texts
    assert "color" not in texts


def test_empty_page_gives_no_elements() -> None:
    assert parse_html(b"<html><body></body></html>") == []


def test_undecodable_bytes_become_replacement_characters() -> None:
    elements = parse_html(b"<p>caf\xe9</p>", charset="utf-8")

    assert elements[0].text == "caf\ufffd"


def test_unknown_charset_falls_back_to_utf8() -> None:
    elements = parse_html("<p>café</p>".encode(), charset="no-such-charset")

    assert elements[0].text == "café"


def test_render_table_pads_missing_cells() -> None:
    cells = (TableCell(0, 0, "a"), TableCell(0, 2, "c"), TableCell(1, 1, "b"))

    assert render_table(cells) == "a |  | c\n | b"
