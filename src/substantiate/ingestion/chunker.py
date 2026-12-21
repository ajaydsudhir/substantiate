"""Split parser elements into the smallest units that keep a location.

A unit is one sentence group, at most `max_chars` long. Long elements are split
at sentence ends, and a sentence longer than the limit is split at whitespace.
Units never overlap, so each piece of text is stored once and points to one
element. Every unit has a location: its page, its section, or the fallback
section "document" when the parser gave neither.
"""

import re
from dataclasses import dataclass

from substantiate.domain.enums import Modality
from substantiate.ingestion.elements import Element

DEFAULT_MAX_CHARS = 1200
FALLBACK_SECTION = "document"
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class Unit:
    text: str
    modality: Modality
    element_index: int  # position of the source element in the parser output
    page: int | None
    section: str
    bbox: tuple[float, float, float, float] | None = None


LINE_BASED = {Modality.TABLE, Modality.CODE}


def _pack(parts: list[str], joiner: str, max_chars: int) -> list[str]:
    """Join parts with `joiner` into pieces of at most max_chars."""
    pieces: list[str] = []
    current = ""
    for part in parts:
        for sub in _hard_split(part, max_chars):
            joined = f"{current}{joiner}{sub}" if current else sub
            if len(joined) <= max_chars:
                current = joined
            else:
                pieces.append(current)
                current = sub
    if current:
        pieces.append(current)
    return pieces


def _pieces(element: Element, max_chars: int) -> list[str]:
    """Tables and code keep their lines; prose packs whole sentences."""
    if element.modality in LINE_BASED:
        lines = [line for line in element.text.split("\n") if line.strip()]
        return _pack(lines, "\n", max_chars)
    sentences = [s for s in _SENTENCE_END.split(element.text.strip()) if s]
    return _pack(sentences, " ", max_chars)


def _hard_split(sentence: str, max_chars: int) -> list[str]:
    """A sentence longer than max_chars, cut at the last space before the limit."""
    if len(sentence) <= max_chars:
        return [sentence]
    parts: list[str] = []
    rest = sentence
    while len(rest) > max_chars:
        cut = rest.rfind(" ", 0, max_chars + 1)
        if cut <= 0:
            cut = max_chars
        parts.append(rest[:cut].strip())
        rest = rest[cut:].strip()
    if rest:
        parts.append(rest)
    return parts


def chunk(elements: list[Element], *, max_chars: int = DEFAULT_MAX_CHARS) -> list[Unit]:
    """Units in element order. Empty elements produce no units."""
    if max_chars < 1:
        raise ValueError("max_chars must be at least 1")
    units: list[Unit] = []
    for index, element in enumerate(elements):
        if not element.text.strip():
            continue
        section = element.section or FALLBACK_SECTION
        for piece in _pieces(element, max_chars):
            units.append(
                Unit(
                    text=piece,
                    modality=element.modality,
                    element_index=index,
                    page=element.page,
                    section=section,
                    bbox=element.bbox,
                )
            )
    return units
