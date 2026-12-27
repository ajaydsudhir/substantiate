import json
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import BaseModel

from substantiate.agents.interfaces import Finding
from substantiate.domain.budget import Limits, Usage
from substantiate.domain.claims import Claim, EvidenceRelationship, TemporalScope
from substantiate.domain.enums import (
    Modality,
    RelationshipType,
    SourceType,
    VerificationMethod,
    VerificationStatus,
)
from substantiate.domain.investigation import EvidenceBundle, Stage, TraceEvent
from substantiate.domain.review import ReviewCandidate, ReviewReason, ReviewRequest
from substantiate.orchestration.snapshot import decode, encode
from substantiate.orchestration.state import SourceFacts, initial_state


def _populated_state() -> dict[str, object]:
    investigation_id = uuid4()
    claim = Claim(
        id=uuid4(),
        investigation_id=investigation_id,
        text="Tool X supports JSON.",
        claim_type="capability",
        temporal_scope=TemporalScope(start=date(2024, 1, 1)),
        verification_status=VerificationStatus.CONTRADICTED,
    )
    evidence_id = uuid4()
    relationship = EvidenceRelationship(
        claim_id=claim.id,
        evidence_id=evidence_id,
        relationship_type=RelationshipType.CONTRADICTS,
        explanation="The page says JSON is not supported.",
        verification_method=VerificationMethod.MODEL,
        verification_status=VerificationStatus.CONTRADICTED,
        verifier_model="cheap-model",
        prompt_version="v1",
    )
    state = initial_state(
        investigation_id=investigation_id,
        session_id=uuid4(),
        query="Does tool X support JSON?",
        limits=Limits(
            max_tokens=1000,
            max_cost_usd=Decimal("1.50"),
            max_calls=10,
            max_seconds=60.0,
        ),
        iteration_limit=3,
        review=True,
    )
    state["claims"] = [claim]
    state["questions"] = [claim]
    state["answers"] = {claim.id: [claim.id]}
    state["extracted_pairs"] = [(claim.id, evidence_id)]
    state["spent"] = Usage(tokens=120, cost_usd=Decimal("0.0123"), calls=2, seconds=1.5)
    state["bundles"] = [
        EvidenceBundle(
            investigation_id=investigation_id,
            worker="web",
            evidence_ids=(evidence_id,),
            rationale="One page.",
        )
    ]
    state["sources"] = {
        evidence_id: SourceFacts(
            origin="https://example.com/x",
            source_type=SourceType.BLOG_POST,
            modality=Modality.TEXT,
            published_on=date(2025, 3, 4),
        )
    }
    state["findings"] = [
        Finding(evidence_id=evidence_id, reading="JSON: no", bbox=(0.1, 0.2, 0.3, 0.4))
    ]
    state["relationships"] = [relationship]
    state["trace"] = [
        TraceEvent(
            id=uuid4(),
            investigation_id=investigation_id,
            sequence=0,
            stage=Stage.VERIFY,
            decision={"verdicts": 1, "note": "ok"},
        )
    ]
    state["reviewed"] = ["conflict:" + str(claim.id)]
    state["review_request"] = ReviewRequest(
        key="conflict:" + str(claim.id),
        reason=ReviewReason.CONFLICT,
        claim_id=claim.id,
        claim_text=claim.text,
        candidates=(
            ReviewCandidate(
                evidence_id=evidence_id,
                relationship_type=RelationshipType.CONTRADICTS,
                verification_status=VerificationStatus.CONTRADICTED,
                explanation="Says no.",
            ),
        ),
    )
    state["answer_claim_ids"] = [claim.id]
    return dict(state)


def test_populated_state_survives_a_json_round_trip() -> None:
    state = _populated_state()

    text = json.dumps(encode(state))
    restored = decode(json.loads(text))

    assert restored == state
    assert isinstance(restored["answer_claim_ids"], list)
    assert isinstance(restored["spent"].cost_usd, Decimal)
    assert isinstance(restored["review_request"].reason, ReviewReason)


def test_encode_refuses_a_type_outside_the_allowlist() -> None:
    class Unknown(BaseModel):
        value: int = 1

    with pytest.raises(TypeError, match="cannot snapshot model Unknown"):
        encode({"x": Unknown()})


def test_encode_refuses_an_unsupported_plain_object() -> None:
    with pytest.raises(TypeError, match="cannot snapshot object"):
        encode({"x": object()})


def test_decode_refuses_an_unknown_type_name() -> None:
    with pytest.raises(ValueError, match="unknown type 'Evil'"):
        decode({"__model__": "Evil", "data": {}})
