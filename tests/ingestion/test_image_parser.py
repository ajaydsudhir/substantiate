"""Standalone image parser: one whole-image element, no model call, no filename."""

import pytest

from substantiate.domain.enums import Modality
from substantiate.ingestion.parsers.base import ParseError
from substantiate.ingestion.parsers.image import ImageParser
from substantiate.ingestion.parsers.registry import ParserRegistry


def test_an_image_is_one_figure_element_with_no_filename_in_its_text() -> None:
    elements = ImageParser().parse(b"\x89PNG\r\n\x1a\nabc", "medical-scan-jane.png")

    assert len(elements) == 1
    assert elements[0].modality is Modality.FIGURE
    assert elements[0].text == "Uploaded image, 11 bytes"
    assert "jane" not in elements[0].text


def test_an_empty_image_is_refused() -> None:
    with pytest.raises(ParseError):
        ImageParser().parse(b"", "empty.png")


def test_registry_routes_each_image_kind_by_extension() -> None:
    registry = ParserRegistry([ImageParser()])

    assert (
        registry.parse("jpeg", b"\xff\xd8\xff", "photo.JPG")[0].modality
        is Modality.FIGURE
    )
    assert registry.parse("webp", b"RIFFxxxxWEBP", "chart.webp")
