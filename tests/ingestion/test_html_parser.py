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


def test_line_break_separates_words() -> None:
    # Regression: <br> added no space, so "foo<br>bar" became "foobar".
    elements = parse_html(b"<p>foo<br>bar</p>")

    assert [e.text for e in elements] == ["foo bar"]


def test_block_start_ends_the_previous_text() -> None:
    # Regression: <p> did not end the text before it, so "Hello<p>World" merged.
    elements = parse_html(b"<div>Hello<p>World</p></div>")

    assert [e.text for e in elements] == ["Hello", "World"]


def test_table_caption_text_is_kept_above_the_rows() -> None:
    page = (
        b"<table><caption>Table 3: F1 on  finance</caption>"
        b"<tr><th>Model</th><th>F1</th></tr><tr><td>A</td><td>0.71</td></tr></table>"
    )

    [table] = [e for e in parse_html(page) if e.modality is Modality.TABLE]

    assert table.text == "Table 3: F1 on finance\nModel | F1\nA | 0.71"
    assert [c.text for c in table.cells] == ["Model", "F1", "A", "0.71"]
