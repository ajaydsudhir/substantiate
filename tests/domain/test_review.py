from uuid import uuid4

from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.enums import (
    RelationshipType,
    VerificationMethod,
    VerificationStatus,
)
from substantiate.domain.review import (
    BEFORE_ANSWER_KEY,
    ReviewReason,
    conflict_key,
    find_review_request,
    stalled_key,
)


def _claim(status: VerificationStatus = VerificationStatus.SUPPORTED) -> Claim:
    return Claim(
        id=uuid4(),
        investigation_id=uuid4(),
        text="Tool X supports JSON.",
        claim_type="capability",
        verification_status=status,
    )


def _rel(claim: Claim, kind: RelationshipType) -> EvidenceRelationship:
    from substantiate.verification.relationship import status_for

    return EvidenceRelationship(
        claim_id=claim.id,
        evidence_id=uuid4(),
        relationship_type=kind,
        explanation="quoted part",
        verification_method=VerificationMethod.MODEL,
        verification_status=status_for(kind),
        verifier_model="m",
        prompt_version="p",
    )


def _find(**overrides: object):  # type: ignore[no-untyped-def]
    options: dict[str, object] = {
        "claims": [],
        "relationships": [],
        "reviewed": frozenset(),
        "stalled": False,
        "budget_left": True,
        "iteration": 2,
        "about_to_answer": False,
        "before_answer": False,
    }
    options.update(overrides)
    return find_review_request(**options)  # type: ignore[arg-type]


def test_contradicted_claim_pauses_with_its_candidates() -> None:
    claim = _claim(VerificationStatus.CONTRADICTED)
    rels = [
        _rel(claim, RelationshipType.SUPPORTS),
        _rel(claim, RelationshipType.CONTRADICTS),
    ]

    request = _find(claims=[claim], relationships=rels)

    assert request is not None
    assert request.reason is ReviewReason.CONFLICT
    assert request.key == conflict_key(claim.id)
    assert request.claim_id == claim.id
    assert {c.relationship_type for c in request.candidates} == {
        RelationshipType.SUPPORTS,
        RelationshipType.CONTRADICTS,
    }


def test_reviewed_conflict_does_not_pause_again() -> None:
    claim = _claim(VerificationStatus.CONTRADICTED)

    assert _find(claims=[claim], reviewed=frozenset({conflict_key(claim.id)})) is None


def test_supported_claims_never_pause() -> None:
    assert _find(claims=[_claim()]) is None


def test_stall_with_budget_left_pauses() -> None:
    request = _find(stalled=True, budget_left=True, iteration=3)

    assert request is not None
    assert request.reason is ReviewReason.STALLED
    assert request.key == stalled_key(3)


def test_stall_without_budget_left_does_not_pause() -> None:
    assert _find(stalled=True, budget_left=False) is None


def test_before_answer_pauses_once_when_requested() -> None:
    first = _find(about_to_answer=True, before_answer=True)
    assert first is not None
    assert first.reason is ReviewReason.BEFORE_ANSWER
    assert first.key == BEFORE_ANSWER_KEY
    assert (
        _find(
            about_to_answer=True,
            before_answer=True,
            reviewed=frozenset({BEFORE_ANSWER_KEY}),
        )
        is None
    )


def test_before_answer_is_off_unless_requested() -> None:
    assert _find(about_to_answer=True, before_answer=False) is None


def test_conflict_is_reported_before_a_stall() -> None:
    claim = _claim(VerificationStatus.CONTRADICTED)

    request = _find(claims=[claim], stalled=True)

    assert request is not None
    assert request.reason is ReviewReason.CONFLICT
