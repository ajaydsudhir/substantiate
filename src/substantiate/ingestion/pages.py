"""Decide which PDF pages carry text and which are image-only.

ADR 0007 routes image-only evidence to the vision tier (commit 102), not to a
separate OCR step. So an image-only page is not turned into text here: its
page image is kept (commit 103) and described lazily when a run needs it.

A page counts as text when the parser produced at least one text, code or
table element for it. Parser output includes any OCR the parser ran on bitmap
regions, so a scanned page with recovered text is a text page.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from substantiate.ingestion.elements import Element


@dataclass(frozen=True)
class PageRoute:
    text_pages: tuple[int, ...]
    image_only_pages: tuple[int, ...]


def route_pages(page_count: int, elements: Iterable[Element]) -> PageRoute:
    """Split pages 1..page_count by whether any element sits on them."""
    if page_count < 0:
        raise ValueError("page_count must not be negative")
    with_text = {e.page for e in elements if e.page is not None}
    text_pages: list[int] = []
    image_only: list[int] = []
    for page in range(1, page_count + 1):
        (text_pages if page in with_text else image_only).append(page)
    return PageRoute(tuple(text_pages), tuple(image_only))
