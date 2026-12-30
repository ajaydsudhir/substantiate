"""The parser protocol and the errors every parser reports."""

from typing import Protocol

from substantiate.ingestion.elements import Element


class ParseError(Exception):
    """The file could not be parsed, or a parser returned elements that break a rule.

    The message names the rule; it never includes file content."""


class Parser(Protocol):
    """Turns the bytes of one upload into elements.

    `kinds` are the sniffed kinds this parser handles (sniff.py). `extensions` are the
    lowercase filename extensions it accepts, such as ".csv". The registry dispatches
    on the (kind, extension) pair, so one kind can have several parsers.

    A parser returns a flat list: a child element names its parent by list index,
    which must point to an earlier element. Each element has a modality and text, and
    its location fields (page, section, bbox, cells, image path) say where it came from.
    """

    kinds: frozenset[str]
    extensions: frozenset[str]

    def parse(self, data: bytes, filename: str) -> list[Element]: ...
