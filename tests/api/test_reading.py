from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from substantiate.api.app import create_app


def _owner(seeded: dict[str, UUID]) -> dict[str, str]:
    """The header the investigation routes need: the session that owns the run."""
    return {"X-Session-ID": str(seeded["session"])}


def _stranger() -> dict[str, str]:
    return {"X-Session-ID": str(uuid4())}


NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
PASSAGE = "Tool X returns JSON when asked."


@pytest.fixture
def client(migrated_engine: Engine) -> Iterator[TestClient]:
    with TestClient(create_app(engine=migrated_engine)) as test_client:
        yield test_client


def test_trace_lists_events_in_order_with_stage_and_cost(
    client: TestClient, seeded: dict[str, UUID]
) -> None:
    response = client.get(
        f"/v1/investigations/{seeded['investigation']}/trace", headers=_owner(seeded)
    )

    assert response.status_code == 200
    events = response.json()
    assert [e["sequence"] for e in events] == [0, 1]
    assert [e["stage"] for e in events] == ["plan", "answer"]
    assert events[0]["decision"] == {"note": "two claims"}
    assert Decimal(events[0]["cost_usd"]) == Decimal("0.01")


def test_claims_carry_their_verdicts_with_provenance(
    client: TestClient, seeded: dict[str, UUID]
) -> None:
    response = client.get(
        f"/v1/investigations/{seeded['investigation']}/claims", headers=_owner(seeded)
    )

    assert response.status_code == 200
    [claim] = response.json()
    assert claim["text"] == "Tool X supports JSON output."
    assert claim["verification_status"] == "pending"
    [verdict] = claim["relationships"]
    assert verdict["evidence_id"] == str(seeded["evidence"])
    assert verdict["relationship_type"] == "supports"
    assert verdict["verification_status"] == "supported"
    assert verdict["verifier_model"] == "claude-haiku-5-5"
    assert verdict["prompt_version"] == "verify-v1"


def test_evidence_shows_location_date_and_tier(
    client: TestClient, seeded: dict[str, UUID]
) -> None:
    response = client.get(f"/v1/evidence/{seeded['evidence']}")

    assert response.status_code == 200
    body = response.json()
    assert body["content"] == PASSAGE
    assert body["location"] == {"page": 3, "section": "Results"}
    assert body["bbox"] == {"x0": 1.0, "y0": 2.0, "x1": 30.0, "y1": 4.0}
    assert body["source"]["origin"] == "doi:10.1000/tool-x"
    assert body["source"]["published_on"] == "2025-03-01"
    assert body["source"]["credibility_tier"] in {"primary", "secondary", "tertiary"}
    assert body["source"]["credibility_rationale"]


def test_unknown_ids_are_404(client: TestClient) -> None:
    assert client.get(f"/v1/evidence/{uuid4()}").status_code == 404
    assert (
        client.get(
            f"/v1/investigations/{uuid4()}/trace", headers=_stranger()
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/v1/investigations/{uuid4()}/claims", headers=_stranger()
        ).status_code
        == 404
    )
