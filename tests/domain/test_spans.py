"""Span types: validation per kind, JSON round trip, and the span on Evidence."""

from typing import Any
from uuid import uuid4

import pytest
from pydantic import TypeAdapter, ValidationError

from substantiate.domain.enums import Modality
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.domain.spans import (
    BoundingBox,
    CellSpan,
    CharSpan,
    JsonPointerSpan,
    LineSpan,
    PageBBoxSpan,
    Span,
    TimeSpan,
    XPathSpan,
)

SPAN = TypeAdapter(Span)

VALID: list[Any] = [
    CharSpan(start=0, end=12),
    CellSpan(ref="B7"),
    CellSpan(ref="A2:C2"),
    JsonPointerSpan(pointer=""),
    JsonPointerSpan(pointer="/items/0/price"),
    JsonPointerSpan(pointer="/a~1b/c~0d"),
    XPathSpan(path="/catalog/book[2]/title"),
    XPathSpan(path="/catalog/book[2]/@id"),
    LineSpan(start=3, end=3),
    PageBBoxSpan(page=2, bbox=BoundingBox(x0=10, y0=20, x1=200, y1=80)),
    TimeSpan(start=0, end=4.5),
]


@pytest.mark.parametrize("span", VALID, ids=lambda s: s.kind)
def test_each_kind_round_trips_through_json(span: Any) -> None:
    dumped = span.model_dump_json()
    assert SPAN.validate_json(dumped) == span
    assert SPAN.validate_python(span.model_dump()) == span


@pytest.mark.parametrize(
    ("factory", "message"),
    [
        (lambda: CharSpan(start=5, end=5), "end > start"),
        (lambda: CharSpan(start=-1, end=2), None),
        (lambda: CellSpan(ref="7B"), "A1"),
        (lambda: CellSpan(ref="a1"), "A1"),
        (lambda: JsonPointerSpan(pointer="items/0"), "start with /"),
        (lambda: JsonPointerSpan(pointer="/bad~2"), "escape"),
        (lambda: XPathSpan(path="catalog/book"), "XPath"),
        (lambda: XPathSpan(path="/catalog/book[0]"), "XPath"),
        (lambda: LineSpan(start=0, end=2), None),
        (lambda: LineSpan(start=4, end=2), "end >= start"),
        (lambda: PageBBoxSpan(page=0, bbox=BoundingBox(x0=0, y0=0, x1=1, y1=1)), None),
        (lambda: TimeSpan(start=2, end=2), "end > start"),
    ],
)
def test_invalid_spans_are_refused(factory: Any, message: str | None) -> None:
    with pytest.raises(ValidationError, match=message):
        factory()


def test_unknown_kind_is_refused_by_the_union() -> None:
    with pytest.raises(ValidationError):
        SPAN.validate_python({"kind": "pixel", "x": 1})


def test_extra_fields_are_refused() -> None:
    with pytest.raises(ValidationError):
        SPAN.validate_python({"kind": "char", "start": 0, "end": 3, "extra": True})


def test_evidence_carries_a_span_and_keeps_it_through_json() -> None:
    text = "Latency fell by 12 percent."
    evidence = Evidence(
        id=uuid4(),
        source_id=uuid4(),
        content=text,
        modality=Modality.TEXT,
        extraction_method="test",
        content_hash=content_hash(text),
        span=CharSpan(start=0, end=len(text)),
    )
    restored = Evidence.model_validate_json(evidence.model_dump_json())
    assert restored.span == CharSpan(start=0, end=len(text))


def test_evidence_without_a_span_is_still_valid() -> None:
    text = "Plain."
    evidence = Evidence(
        id=uuid4(),
        source_id=uuid4(),
        content=text,
        modality=Modality.TEXT,
        extraction_method="test",
        content_hash=content_hash(text),
    )
    assert evidence.span is None
