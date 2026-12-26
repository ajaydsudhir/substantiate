from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.api.app import create_app
from substantiate.api.schemas import display_for
from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.enums import (
    Modality,
    RelationshipType,
    VerificationMethod,
    VerificationStatus,
)
from substantiate.storage.orm import InvestigationRow
from substantiate.storage.session_repository import SessionRepository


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


def _add_unsupported_claim(engine: Engine, seeded: dict[str, UUID]) -> UUID:
    """A second claim whose only verdict contradicts its evidence: no support."""
    claim = Claim(
        id=uuid4(),
        investigation_id=seeded["investigation"],
        text="Tool X is free.",
        claim_type="pricing",
    )
    verdict = EvidenceRelationship(
        claim_id=claim.id,
        evidence_id=seeded["evidence"],
        relationship_type=RelationshipType.CONTRADICTS,
        explanation="The passage says nothing about price.",
        verification_method=VerificationMethod.MODEL,
        verification_status=VerificationStatus.CONTRADICTED,
        verifier_model="claude-haiku-5-5",
        prompt_version="verify-v1",
    )
    with Session(engine) as db:
        repo = SessionRepository(db)
        repo.add_claim(claim)
        repo.add_relationship(verdict)
        db.commit()
    return claim.id


def test_answer_lists_each_claim_with_its_cited_evidence(
    client: TestClient, seeded: dict[str, UUID]
) -> None:
    response = client.get(
        f"/v1/investigations/{seeded['investigation']}", headers=_owner(seeded)
    )

    assert response.status_code == 200
    [claim] = response.json()["claims"]
    assert claim["id"] == str(seeded["claim"])
    assert claim["text"] == "Tool X supports JSON output."
    [item] = claim["evidence"]
    assert item["evidence_id"] == str(seeded["evidence"])
    assert item["excerpt"] == PASSAGE
    assert item["origin"] == "doi:10.1000/tool-x"
    assert item["source_type"] == "peer_reviewed_paper"
    assert item["published_on"] == "2025-03-01"
    assert item["credibility_tier"] == "primary"
    assert item["relationship_type"] == "supports"
    assert item["verification_status"] == "supported"
    assert item["explanation"] == "The passage states it directly."


def test_claim_without_support_is_marked_and_quotes_nothing(
    migrated_engine: Engine, client: TestClient, seeded: dict[str, UUID]
) -> None:
    unsupported_id = _add_unsupported_claim(migrated_engine, seeded)

    response = client.get(
        f"/v1/investigations/{seeded['investigation']}", headers=_owner(seeded)
    )

    by_id = {claim["id"]: claim for claim in response.json()["claims"]}
    assert by_id[str(unsupported_id)]["evidence"] == []
    assert by_id[str(seeded["claim"])]["evidence"]


def test_answer_sentences_name_their_claims_in_body_order(
    migrated_engine: Engine, client: TestClient, seeded: dict[str, UUID]
) -> None:
    unsupported_id = _add_unsupported_claim(migrated_engine, seeded)
    with Session(migrated_engine) as db:
        row = db.get(InvestigationRow, seeded["investigation"])
        assert row is not None
        row.answer = "Verified: done.\n\nTool X supports JSON output."
        row.answer_claim_ids = [str(seeded["claim"])]
        db.commit()

    body = client.get(
        f"/v1/investigations/{seeded['investigation']}", headers=_owner(seeded)
    ).json()

    assert body["sentences"] == [
        {"claim_id": str(seeded["claim"]), "text": "Tool X supports JSON output."}
    ]
    assert body["sentences"][0]["text"] in body["answer"]
    assert str(unsupported_id) not in {s["claim_id"] for s in body["sentences"]}


@pytest.mark.parametrize(
    ("modality", "display"),
    [
        (Modality.TEXT, "text"),
        (Modality.CODE, "text"),
        (Modality.TABLE, "table"),
        (Modality.FIGURE, "image"),
        (Modality.CHART, "image"),
    ],
)
def test_each_evidence_has_a_display_type(modality: Modality, display: str) -> None:
    assert display_for(modality) == display


def test_cited_evidence_carries_its_display_type(
    client: TestClient, seeded: dict[str, UUID]
) -> None:
    response = client.get(
        f"/v1/investigations/{seeded['investigation']}", headers=_owner(seeded)
    )

    [item] = response.json()["claims"][0]["evidence"]
    assert item["display"] == "text"


def test_answer_reports_its_stored_confidence(
    migrated_engine: Engine, client: TestClient, seeded: dict[str, UUID]
) -> None:
    with Session(migrated_engine) as db:
        row = db.get(InvestigationRow, seeded["investigation"])
        assert row is not None
        row.answer_status = "limited"
        row.answer_confidence = "medium"
        db.commit()

    body = client.get(
        f"/v1/investigations/{seeded['investigation']}", headers=_owner(seeded)
    ).json()

    assert body["answer_status"] == "limited"
    assert body["answer_confidence"] == "medium"
