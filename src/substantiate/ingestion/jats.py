"""JATS XML (PubMed Central full text) to elements: one element per body paragraph.

Each paragraph keeps its heading path ("Results > Cohort"), so a claim can cite a
section. Figures, tables, captions and the reference list are skipped: their text is
not body prose. An article is open access when its XML states a licence.
"""

import xml.etree.ElementTree as ET

from substantiate.domain.enums import Modality
from substantiate.ingestion.elements import Element
from substantiate.ingestion.parsers.base import ParseError

_TRANSPARENT = frozenset({"sec", "list", "list-item"})


def _text(node: ET.Element) -> str:
    return " ".join("".join(node.itertext()).split())


def _article(data: bytes) -> ET.Element:
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        raise ParseError("JATS XML is not well formed") from None
    article = root if root.tag == "article" else root.find("article")
    if article is None:
        raise ParseError("JATS XML has no article element")
    return article


def is_open_access(data: bytes) -> bool:
    """True when the article's XML states a licence (its permissions block)."""
    try:
        return _article(data).find("front/article-meta/permissions/license") is not None
    except ParseError:
        return False


def parse_jats(data: bytes) -> list[Element]:
    body = _article(data).find("body")
    if body is None:
        raise ParseError("JATS article has no body")
    elements: list[Element] = []
    _walk(body, [], elements)
    if not elements:
        raise ParseError("JATS body has no paragraphs")
    return elements


def _walk(node: ET.Element, headings: list[str], out: list[Element]) -> None:
    for child in node:
        if child.tag == "sec":
            title = child.find("title")
            path = (
                headings + [_text(title)]
                if title is not None and _text(title)
                else headings
            )
            _walk(child, path, out)
        elif child.tag in _TRANSPARENT:
            _walk(child, headings, out)
        elif child.tag == "p":
            text = _text(child)
            if text:
                out.append(
                    Element(
                        text=text,
                        modality=Modality.TEXT,
                        section=" > ".join(headings) or None,
                    )
                )
