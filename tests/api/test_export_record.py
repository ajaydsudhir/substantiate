"""Export record: skipped sources and spans (task 11.2). No database needed."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

from pydantic import JsonValue

from substantiate.api.export import skipped_sources
from substantiate.api.schemas import EvidenceOut, TraceEventOut
from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Evidence, Location, content_hash
from substantiate.domain.spans import CellSpan
from substantiate.storage.views import EvidenceView, SourceView


def _event(sequence: int, decision: dict[str, JsonValue]) -> TraceEventOut:
    return TraceEventOut(
        sequence=sequence,
        stage="interpret",
        decision=decision,
        cost_usd=Decimal(0),
        agent="orchestrator",
    )


def test_skipped_sources_lists_only_sources_not_searched() -> None:
    trace = [
        _event(0, {"domains": ["finance"]}),
        _event(
            1,
            {
                "source": "fred",
                "outcome": "not searched",
                "reason": "no key",
                "variable": "FRED_API_KEY",
            },
        ),
        _event(2, {"verified": 1}),
    ]

    [skipped] = skipped_sources(trace)

    assert skipped.source == "fred"
    assert skipped.reason == "no key"
    assert skipped.variable == "FRED_API_KEY"


def test_no_skipped_sources_gives_an_empty_list() -> None:
    assert skipped_sources([_event(0, {"verified": 1})]) == []


def test_evidence_json_carries_its_span() -> None:
    source_id = uuid4()
    evidence = Evidence(
        id=uuid4(),
        source_id=source_id,
        content="Revenue 4.2",
        modality=Modality.TABLE,
        location=Location(page=3),
        extraction_method="test",
        content_hash=content_hash("Revenue 4.2"),
    )
    view = EvidenceView(
        evidence=evidence,
        source=SourceView(
            id=source_id,
            origin="https://example.com/report",
            source_type=SourceType.OFFICIAL_REPORT.value,
            publisher=None,
            published_on=date(2025, 1, 1),
            credibility_tier=None,
            credibility_rationale=None,
        ),
        span=CellSpan(ref="B2"),
    )

    body = EvidenceOut.of(view, has_image=False).model_dump(mode="json")

    assert body["span"] == {"kind": "cells", "ref": "B2"}
