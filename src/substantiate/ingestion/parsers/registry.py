"""Dispatch an upload to the parser for its sniffed kind, and check what it returns."""

import os
from collections.abc import Iterable

from substantiate.ingestion.elements import Element
from substantiate.ingestion.parsers.base import ParseError, Parser


class NoParser(Exception):
    """No parser is registered for this kind of file."""


class ParserRegistry:
    def __init__(self, parsers: Iterable[Parser]) -> None:
        self._by_pair: dict[tuple[str, str], Parser] = {}
        for parser in parsers:
            for kind in parser.kinds:
                for extension in parser.extensions:
                    pair = (kind, extension)
                    if pair in self._by_pair:
                        raise ValueError(
                            f"two parsers registered for {kind!r} {extension!r}"
                        )
                    self._by_pair[pair] = parser

    def parse(self, kind: str, data: bytes, filename: str) -> list[Element]:
        extension = os.path.splitext(filename.lower())[1]
        parser = self._by_pair.get((kind, extension))
        if parser is None:
            raise NoParser(f"no parser for kind {kind!r} and extension {extension!r}")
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
