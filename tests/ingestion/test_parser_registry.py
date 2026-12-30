"""Parser protocol and dispatch by sniffed type, tested with fake parsers."""

import pytest

from substantiate.domain.enums import Modality
from substantiate.ingestion.elements import Element
from substantiate.ingestion.parsers.base import ParseError
from substantiate.ingestion.parsers.registry import NoParser, ParserRegistry


class FakeParser:
    """Returns fixed elements for one sniffed kind; records what it was given."""

    def __init__(
        self, kind: str, elements: list[Element], extension: str = ".txt"
    ) -> None:
        self.kinds = frozenset({kind})
        self.extensions = frozenset({extension})
        self._elements = elements
        self.seen: list[tuple[bytes, str]] = []

    def parse(self, data: bytes, filename: str) -> list[Element]:
        self.seen.append((data, filename))
        return list(self._elements)


class BrokenParser:
    kinds = frozenset({"text"})
    extensions = frozenset({".txt"})

    def parse(self, data: bytes, filename: str) -> list[Element]:
        raise ValueError("cannot read this file")


def _text(value: str, parent: int | None = None) -> Element:
    return Element(text=value, modality=Modality.TEXT, parent=parent)


def test_the_registry_dispatches_by_the_sniffed_kind() -> None:
    parser = FakeParser("text", [_text("hello")])
    registry = ParserRegistry([parser])

    elements = registry.parse("text", b"hello", "notes.txt")

    assert [element.text for element in elements] == ["hello"]
    assert parser.seen == [(b"hello", "notes.txt")]


def test_a_kind_with_no_parser_is_refused() -> None:
    registry = ParserRegistry([FakeParser("text", [_text("x")])])

    with pytest.raises(NoParser, match="pdf"):
        registry.parse("pdf", b"%PDF-", "paper.pdf")


def test_two_parsers_for_one_kind_and_extension_are_refused_at_registration() -> None:
    with pytest.raises(ValueError, match="'text' '.txt'"):
        ParserRegistry(
            [FakeParser("text", [_text("a")]), FakeParser("text", [_text("b")])]
        )


def test_one_kind_can_have_parsers_for_different_extensions() -> None:
    csv_parser = FakeParser("text", [_text("csv row")], extension=".csv")
    txt_parser = FakeParser("text", [_text("txt row")], extension=".txt")
    registry = ParserRegistry([csv_parser, txt_parser])

    assert [e.text for e in registry.parse("text", b"x", "a.csv")] == ["csv row"]
    assert [e.text for e in registry.parse("text", b"x", "a.TXT")] == ["txt row"]


def test_an_extension_with_no_parser_is_refused() -> None:
    registry = ParserRegistry([FakeParser("text", [_text("x")], extension=".csv")])

    with pytest.raises(NoParser, match=r"'\.json'"):
        registry.parse("text", b"{}", "data.json")


def test_a_parser_error_is_reported_as_a_parse_error() -> None:
    registry = ParserRegistry([BrokenParser()])

    with pytest.raises(ParseError, match="cannot read this file"):
        registry.parse("text", b"x", "notes.txt")


def test_a_child_points_at_an_earlier_element() -> None:
    elements = [_text("table"), _text("cell", parent=0)]
    registry = ParserRegistry([FakeParser("text", elements)])

    assert len(registry.parse("text", b"x", "t.txt")) == 2


def test_a_parent_index_outside_the_list_is_refused() -> None:
    registry = ParserRegistry([FakeParser("text", [_text("cell", parent=3)])])

    with pytest.raises(ParseError, match="parent"):
        registry.parse("text", b"x", "t.txt")


def test_a_parent_that_comes_later_is_refused() -> None:
    elements = [_text("cell", parent=1), _text("table")]
    registry = ParserRegistry([FakeParser("text", elements)])

    with pytest.raises(ParseError, match="parent"):
        registry.parse("text", b"x", "t.txt")


def test_an_element_with_empty_text_is_refused() -> None:
    registry = ParserRegistry([FakeParser("text", [_text("   ")])])

    with pytest.raises(ParseError, match="empty"):
        registry.parse("text", b"x", "t.txt")


def test_a_parser_that_returns_nothing_is_allowed() -> None:
    # An empty file has no evidence; the pipeline decides what that means.
    registry = ParserRegistry([FakeParser("text", [])])

    assert registry.parse("text", b"", "empty.txt") == []
