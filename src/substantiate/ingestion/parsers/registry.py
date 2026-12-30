"""Dispatch an upload to the parser for its sniffed kind, and check what it returns."""

from collections.abc import Iterable

from substantiate.ingestion.elements import Element
from substantiate.ingestion.parsers.base import ParseError, Parser


class NoParser(Exception):
    """No parser is registered for this kind of file."""


class ParserRegistry:
    def __init__(self, parsers: Iterable[Parser]) -> None:
        self._by_kind: dict[str, Parser] = {}
        for parser in parsers:
            for kind in parser.kinds:
                if kind in self._by_kind:
                    raise ValueError(f"two parsers registered for kind {kind!r}")
                self._by_kind[kind] = parser

    def parse(self, kind: str, data: bytes, filename: str) -> list[Element]:
        parser = self._by_kind.get(kind)
        if parser is None:
            raise NoParser(f"no parser for kind {kind!r}")
        try:
            elements = parser.parse(data, filename)
        except ParseError:
            raise
        except Exception as error:
            raise ParseError(str(error)) from error
        _check(elements)
        return elements


def _check(elements: list[Element]) -> None:
    for index, element in enumerate(elements):
        if not element.text.strip():
            raise ParseError(f"element {index} is empty")
        if element.parent is not None and not 0 <= element.parent < index:
            raise ParseError(
                f"element {index} names parent {element.parent}, "
                "which must come earlier"
            )
