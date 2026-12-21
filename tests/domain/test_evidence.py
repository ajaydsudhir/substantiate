from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import (
    BoundingBox,
    Evidence,
    Location,
    Source,
    content_hash,
    normalise_text,
)


def _evidence_data(**overrides: Any) -> dict[str, Any]:
    text = "Latency fell by 12 percent."
    data: dict[str, Any] = {
        "id": uuid4(),
        "source_id": uuid4(),
        "content": text,
        "modality": Modality.TEXT,
        "extraction_method": "docling",
        "content_hash": content_hash(text),
    }
    data.update(overrides)
    return data


def test_source_accepts_minimal_valid_input() -> None:
    source = Source.model_validate(
        {
            "id": uuid4(),
            "source_type": SourceType.PREPRINT,
            "origin": "arXiv:2101.00001",
        }
    )

    assert source.publisher is None


def test_source_rejects_empty_origin() -> None:
    with pytest.raises(ValidationError, match="origin"):
        Source.model_validate(
            {"id": uuid4(), "source_type": SourceType.PREPRINT, "origin": ""}
        )


def test_source_rejects_unknown_type() -> None:
    with pytest.raises(ValidationError):
        Source.model_validate(
            {"id": uuid4(), "source_type": "tweet", "origin": "https://example.org"}
        )


def test_evidence_accepts_valid_input() -> None:
    evidence = Evidence.model_validate(_evidence_data())

    assert evidence.content_hash == content_hash("Latency fell by 12 percent.")


def test_evidence_rejects_hash_that_does_not_match_content() -> None:
    with pytest.raises(ValidationError, match="does not match"):
        Evidence.model_validate(_evidence_data(content_hash="0" * 64))


def test_evidence_rejects_malformed_hash() -> None:
    with pytest.raises(ValidationError, match="64 lowercase hex"):
        Evidence.model_validate(_evidence_data(content_hash="ABC"))


def test_evidence_rejects_empty_content() -> None:
    with pytest.raises(ValidationError):
        Evidence.model_validate(
            _evidence_data(content="", content_hash=content_hash(""))
        )


def test_evidence_rejects_being_its_own_parent() -> None:
    data = _evidence_data()
    data["parent_element_id"] = data["id"]

    with pytest.raises(ValidationError, match="own parent"):
        Evidence.model_validate(data)


def test_evidence_rejects_page_zero() -> None:
    with pytest.raises(ValidationError):
        Evidence.model_validate(_evidence_data(location={"page": 0}))


def test_bbox_rejects_inverted_corners() -> None:
    with pytest.raises(ValidationError, match="x0 < x1"):
        BoundingBox(x0=10, y0=0, x1=5, y1=20)


def test_bbox_rejects_negative_coordinates() -> None:
    with pytest.raises(ValidationError):
        BoundingBox(x0=-1, y0=0, x1=5, y1=20)


def test_hash_ignores_whitespace_changes_only() -> None:
    assert content_hash("a  b\n c") == content_hash("a b c")
    assert content_hash("a b") != content_hash("a c")
    assert normalise_text("  x \t y  ") == "x y"


def test_location_can_hold_a_page_store_path() -> None:
    location = Location(page=3, section="Results", image_path="figures/x/crop.png")

    assert location.image_path == "figures/x/crop.png"


def test_location_still_refuses_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        Location.model_validate({"page": 1, "unknown": "x"})
