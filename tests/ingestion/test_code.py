"""Code and notebook parser: symbols, line ranges, fallbacks and notebook cells."""

import json

import pytest

from substantiate.domain.enums import Modality
from substantiate.ingestion.parsers import code
from substantiate.ingestion.parsers.base import ParseError
from substantiate.ingestion.parsers.code import WINDOW_LINES, CodeParser
from substantiate.ingestion.sniff import check_upload


def _spans(elements) -> list[tuple[str | None, tuple[int, int] | None]]:
    return [(e.section, e.line_range) for e in elements]


def test_python_symbols_have_exact_lines_and_decorators_included() -> None:
    source = (
        b"import os\n"
        b"\n"
        b"@decorator\n"
        b"def f(x):\n"
        b"    return x\n"
        b"\n"
        b"class A:\n"
        b"    def m(self):\n"
        b"        return 1\n"
    )
    elements = CodeParser().parse(source, "module.py")

    assert _spans(elements) == [
        ("module", (1, 1)),
        ("f", (3, 5)),
        ("A", (7, 9)),
    ]
    assert elements[1].text == "@decorator\ndef f(x):\n    return x"
    assert all(e.modality is Modality.CODE for e in elements)


def test_python_module_code_between_symbols_is_one_run_per_gap() -> None:
    source = b"X = 1\nY = 2\n\ndef g():\n    pass\nZ = 3\n"
    elements = CodeParser().parse(source, "gaps.py")

    assert _spans(elements) == [
        ("module", (1, 2)),
        ("g", (4, 5)),
        ("module", (6, 6)),
    ]


def test_python_that_does_not_parse_is_refused() -> None:
    with pytest.raises(ParseError, match="does not parse at line 1"):
        CodeParser().parse(b"def broken(:\n", "bad.py")


def test_javascript_function_and_class_with_export() -> None:
    source = (
        b"const k = 1;\n"
        b"export function hello(name) {\n"
        b"  return 'hi ' + name;\n"
        b"}\n"
        b"class Box {\n"
        b"  constructor() {}\n"
        b"}\n"
    )
    elements = CodeParser().parse(source, "app.js")

    assert _spans(elements) == [
        ("module", (1, 1)),
        ("hello", (2, 4)),
        ("Box", (5, 7)),
    ]


def test_typescript_interface_and_jsx_component_in_tsx() -> None:
    ts = (
        b"export interface P { x: number }\n"
        b"export const y = 2;\n"
        b"function g(): void {}\n"
    )
    assert _spans(CodeParser().parse(ts, "types.ts")) == [
        ("P", (1, 1)),
        ("module", (2, 2)),
        ("g", (3, 3)),
    ]

    tsx = b"export function App() {\n  return <div>hi</div>;\n}\n"
    assert _spans(CodeParser().parse(tsx, "App.tsx")) == [("App", (1, 3))]


def test_other_languages_fall_back_to_line_windows() -> None:
    lines = [f"line {n}" for n in range(1, 2 * WINDOW_LINES + 11)]
    source = "\n".join(lines).encode()

    elements = CodeParser().parse(source, "main.go")

    assert [e.line_range for e in elements] == [
        (1, WINDOW_LINES),
        (WINDOW_LINES + 1, 2 * WINDOW_LINES),
        (2 * WINDOW_LINES + 1, 2 * WINDOW_LINES + 10),
    ]
    assert all(e.section is None for e in elements)


def test_empty_source_gives_no_elements() -> None:
    assert CodeParser().parse(b"\n\n", "empty.py") == []


def test_source_must_be_utf8() -> None:
    with pytest.raises(ParseError):
        CodeParser().parse(b"x = '\xff'\n", "bad.py")


def test_notebook_gives_one_element_per_non_empty_cell() -> None:
    notebook = {
        "cells": [
            {"cell_type": "markdown", "source": ["# Title\n", "Intro."]},
            {"cell_type": "code", "source": ["import math\n", "math.pi"]},
            {"cell_type": "code", "source": []},
            {"cell_type": "raw", "source": "skip me"},
        ]
    }
    elements = CodeParser().parse(json.dumps(notebook).encode(), "analysis.ipynb")

    assert [(e.section, e.modality, e.text) for e in elements] == [
        ("cell 1", Modality.TEXT, "# Title\nIntro."),
        ("cell 2", Modality.CODE, "import math\nmath.pi"),
    ]


def test_notebook_errors_are_parse_errors() -> None:
    with pytest.raises(ParseError, match="not valid JSON"):
        CodeParser().parse(b"{", "bad.ipynb")
    with pytest.raises(ParseError, match="no cell list"):
        CodeParser().parse(b'{"cells": 3}', "bad2.ipynb")


def test_notebook_cell_limit_is_enforced(monkeypatch) -> None:
    monkeypatch.setattr(code, "MAX_CELLS", 1)
    notebook = {"cells": [{"cell_type": "code", "source": "x"}] * 2}

    with pytest.raises(ParseError, match="more than 1 cells"):
        CodeParser().parse(json.dumps(notebook).encode(), "many.ipynb")


def test_sniffer_accepts_code_and_notebook_extensions() -> None:
    assert check_upload("tool.py", b"print(1)\n") == "text"
    assert check_upload("main.go", b"package main\n") == "text"
    assert check_upload("analysis.ipynb", b'{"cells": []}') == "text"
