from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from substantiate.domain.investigation import (
    EvidenceBundle,
    Investigation,
    Stage,
    TraceEvent,
)


def _investigation(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": uuid4(),
        "session_id": uuid4(),
        "query": "Does the vendor's latency claim hold?",
        "created_at": datetime(2026, 12, 13, 12, 0, tzinfo=UTC),
    }
    data.update(overrides)
    return data


def test_investigation_starts_running_by_default() -> None:
    investigation = Investigation.model_validate(_investigation())

    assert investigation.status == "running"
    assert investigation.query_type is None


def test_investigation_rejects_naive_timestamp() -> None:
    with pytest.raises(ValidationError, match="timezone-aware"):
        Investigation.model_validate(_investigation(created_at=datetime(2026, 1, 1)))


def test_trace_event_defaults_to_zero_cost() -> None:
    event = TraceEvent(
        id=uuid4(),
        investigation_id=uuid4(),
        sequence=0,
        stage=Stage.PLAN,
        decision={"tasks": 3},
    )

    assert event.cost_usd == Decimal(0)


def test_trace_event_rejects_negative_cost_and_sequence() -> None:
    base: dict[str, Any] = {
        "id": uuid4(),
        "investigation_id": uuid4(),
        "stage": Stage.VERIFY,
        "decision": {},
    }
    with pytest.raises(ValidationError):
        TraceEvent(**base, sequence=0, cost_usd=Decimal("-0.01"))
    with pytest.raises(ValidationError):
        TraceEvent(**base, sequence=-1)


def test_bundle_rejects_repeated_evidence_ids() -> None:
    same = uuid4()

    with pytest.raises(ValidationError, match="must not repeat"):
        EvidenceBundle(
            investigation_id=uuid4(),
            worker="web",
            evidence_ids=(same, same),
            rationale="two copies of one passage",
        )


def test_bundle_rejects_long_rationale() -> None:
    with pytest.raises(ValidationError):
        EvidenceBundle(
            investigation_id=uuid4(),
            worker="web",
            evidence_ids=(uuid4(),),
            rationale="x" * 501,
        )
