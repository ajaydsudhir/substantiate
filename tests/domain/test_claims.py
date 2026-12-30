from datetime import date
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from substantiate.domain.claims import (
    TEXTUAL_MODALITIES,
    Claim,
    EvidenceRelationship,
    RequiredEvidence,
    TemporalScope,
)
from substantiate.domain.enums import (
    Modality,
    RelationshipType,
    VerificationMethod,
    VerificationStatus,
)


def _relationship(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "claim_id": uuid4(),
        "evidence_id": uuid4(),
        "relationship_type": RelationshipType.SUPPORTS,
        "explanation": "The table reports the same figure.",
        "verification_method": VerificationMethod.MODEL,
        "verification_status": VerificationStatus.SUPPORTED,
        "verifier_model": "claude-haiku-5-5",
        "prompt_version": "verify-v1",
    }
    data.update(overrides)
    return data


def test_claim_defaults_to_pending_with_text_requirement() -> None:
    claim = Claim(
        id=uuid4(),
        investigation_id=uuid4(),
        text="Revenue grew in 2024.",
        claim_type="factual",
    )

    assert claim.verification_status is VerificationStatus.PENDING
    assert claim.required_evidence.modalities == TEXTUAL_MODALITIES
    assert Modality.TEXT in claim.required_evidence.modalities
    assert claim.required_evidence.min_independent_sources == 1


def test_temporal_scope_rejects_start_after_end() -> None:
    with pytest.raises(ValidationError, match="starts after it ends"):
        TemporalScope(start=date(2025, 1, 1), end=date(2024, 1, 1))


def test_temporal_scope_allows_open_ends() -> None:
    assert TemporalScope(start=date(2024, 1, 1)).end is None


def test_required_evidence_rejects_zero_sources() -> None:
    with pytest.raises(ValidationError):
        RequiredEvidence(min_independent_sources=0)


def test_model_verdict_needs_verifier_model_and_prompt_version() -> None:
    with pytest.raises(ValidationError, match="verifier_model and prompt_version"):
        EvidenceRelationship.model_validate(_relationship(prompt_version=None))


def test_rule_verdict_does_not_need_model_fields() -> None:
    relationship = EvidenceRelationship.model_validate(
        _relationship(
            verification_method=VerificationMethod.RULE,
            verifier_model=None,
            prompt_version=None,
        )
    )

    assert relationship.verifier_model is None


def test_relationship_rejects_empty_explanation() -> None:
    with pytest.raises(ValidationError):
        EvidenceRelationship.model_validate(_relationship(explanation=""))
