"""Source code and notebooks to elements, one per symbol.

Python symbols come from the standard-library `ast` module (exact line ranges).
JavaScript, JSX, TypeScript and TSX symbols come from tree-sitter grammars. Top-level
code that is not a symbol becomes a "module" element per run of lines. Other languages,
and anything tree-sitter cannot split, fall back to fixed windows of lines with no
symbol name. Notebooks give one element per cell.

Every code element names its file's line range, so an answer can cite exact lines.
"""

import ast
import json
import os

import tree_sitter_javascript as tree_sitter_js
import tree_sitter_typescript as tree_sitter_ts
from tree_sitter import Language, Parser

from substantiate.domain.enums import Modality
from substantiate.ingestion.elements import Element
from substantiate.ingestion.parsers.base import ParseError

# Lines per window for languages without a symbol grammar here.
WINDOW_LINES = 80
MAX_CELLS = 10_000
# (name, first line, last line), 1-based inclusive.
Span = tuple[str, int, int]

JS_EXTENSIONS = frozenset({".js", ".mjs", ".cjs", ".jsx"})
TS_EXTENSIONS = frozenset({".ts", ".mts", ".cts", ".tsx"})
WINDOW_EXTENSIONS = frozenset(
    {
        ".go",
        ".java",
        ".rs",
        ".c",
        ".h",
        ".cc",
        ".cpp",
        ".hpp",
        ".cs",
        ".rb",
        ".php",
        ".kt",
        ".swift",
        ".scala",
        ".sh",
        ".sql",
        ".r",
        ".toml",
        ".ini",
        ".cfg",
    }
)
CODE_EXTENSIONS = JS_EXTENSIONS | TS_EXTENSIONS | WINDOW_EXTENSIONS | {".py", ".ipynb"}

# Top-level declarations that are symbols, by tree-sitter node type.
TS_SYMBOLS = frozenset(
    {
        "function_declaration",
        "generator_function_declaration",
        "class_declaration",
        "abstract_class_declaration",
        "interface_declaration",
        "enum_declaration",
        "type_alias_declaration",
    }
)

_JS_LANGUAGE = Language(tree_sitter_js.language())
_TS_LANGUAGE = Language(tree_sitter_ts.language_typescript())
_TSX_LANGUAGE = Language(tree_sitter_ts.language_tsx())


class CodeParser:
    kinds = frozenset({"text"})
    extensions = CODE_EXTENSIONS

    def parse(self, data: bytes, filename: str) -> list[Element]:
        name = filename.lower()
        if name.endswith(".ipynb"):
            return _notebook_elements(data)
        text = _decode(data)
        suffix = os.path.splitext(name)[1]
        if suffix == ".py":
            spans = _python_spans(text)
        elif suffix in JS_EXTENSIONS:
            spans = _tree_sitter_spans(text, _JS_LANGUAGE)
        elif suffix == ".tsx":
            spans = _tree_sitter_spans(text, _TSX_LANGUAGE)
        elif suffix in TS_EXTENSIONS:
            spans = _tree_sitter_spans(text, _TS_LANGUAGE)
        else:
            spans = None
        if spans is None:
            return _window_elements(text)
        return _span_elements(text, spans)


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ParseError("source file is not valid UTF-8") from error


def _python_spans(text: str) -> list[Span]:
    try:
        module = ast.parse(text)
    except SyntaxError as error:
        raise ParseError(
            f"python source does not parse at line {error.lineno}"
        ) from error
    spans: list[Span] = []
    for node in module.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            spans.append((node.name, first, node.end_lineno or node.lineno))
    return spans


def _tree_sitter_spans(text: str, language: Language) -> list[Span]:
    parser = Parser(language)
    root = parser.parse(text.encode("utf-8")).root_node
    spans: list[Span] = []
    for node in root.children:
        declaration = node
        if node.type == "export_statement":
            inner = node.child_by_field_name("declaration")
            if inner is None:
                continue
            declaration = inner
        if declaration.type not in TS_SYMBOLS:
            continue
        name_node = declaration.child_by_field_name("name")
        name = "(anonymous)"
        if name_node is not None and name_node.text is not None:
            name = name_node.text.decode("utf-8")
        spans.append((name, node.start_point.row + 1, node.end_point.row + 1))
    return spans


def _span_elements(text: str, spans: list[Span]) -> list[Element]:
    """One element per symbol, plus one per run of unclaimed non-blank lines."""
    lines = text.splitlines()
    covered: set[int] = set()
    ordered = sorted(spans, key=lambda span: span[1])
    for _, first, last in ordered:
        covered.update(range(first, last + 1))
    segments: list[Span] = list(ordered)
    run_start: int | None = None
    for number, line in enumerate(lines, start=1):
        free = number not in covered and bool(line.strip())
        if free and run_start is None:
            run_start = number
        elif not free and run_start is not None:
            segments.append(("module", run_start, number - 1))
            run_start = None
    if run_start is not None:
        segments.append(("module", run_start, len(lines)))
    segments.sort(key=lambda span: span[1])
    elements: list[Element] = []
    for name, first, last in segments:
        body = "\n".join(lines[first - 1 : last]).rstrip()
        if body.strip():
            elements.append(
                Element(
                    text=body,
                    modality=Modality.CODE,
                    section=name,
                    line_range=(first, last),
                )
            )
    return elements


def _window_elements(text: str) -> list[Element]:
    lines = text.splitlines()
    elements: list[Element] = []
    for start in range(0, len(lines), WINDOW_LINES):
        first, last = start + 1, min(start + WINDOW_LINES, len(lines))
        body = "\n".join(lines[start:last]).rstrip()
        if body.strip():
            elements.append(
                Element(
                    text=body,
                    modality=Modality.CODE,
                    line_range=(first, last),
                )
            )
    return elements


def _notebook_elements(data: bytes) -> list[Element]:
    text = _decode(data)
    try:
        notebook = json.loads(text)
    except json.JSONDecodeError as error:
        raise ParseError("notebook is not valid JSON") from error
    cells = notebook.get("cells") if isinstance(notebook, dict) else None
    if not isinstance(cells, list):
        raise ParseError("notebook has no cell list")
    if len(cells) > MAX_CELLS:
        raise ParseError(f"notebook has more than {MAX_CELLS} cells")
    elements: list[Element] = []
    for index, cell in enumerate(cells, start=1):
        if not isinstance(cell, dict):
            continue
        source = cell.get("source", "")
        body = "".join(source) if isinstance(source, list) else str(source)
        body = body.strip()
        if not body:
            continue
        kind = cell.get("cell_type")
        modality = {"code": Modality.CODE, "markdown": Modality.TEXT}.get(kind)
        if modality is None:
            continue
        elements.append(Element(text=body, modality=modality, section=f"cell {index}"))
    return elements
