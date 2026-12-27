"""Step 254: a person's decision is checked against the pending request and applied to
the saved state (ADR 0018). These tests call the pure rules; no graph, no database."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from substantiate.domain.budget import Limits
from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.enums import (
    RelationshipType,
    VerificationMethod,
    VerificationStatus,
)
from substantiate.domain.investigation import Stage
from substantiate.domain.review import (
    ConfirmClaim,
    DropEvidence,
    RequestSearch,
    ReviewCandidate,
    ReviewReason,
    ReviewRequest,
    SelectEvidence,
    conflict_key,
)
from substantiate.orchestration.decisions import DecisionRefused, apply_decision
from substantiate.orchestration.state import InvestigationState, initial_state

AT = datetime(2026, 12, 27, 10, 0, tzinfo=UTC)
LIMITS = Limits(
    max_tokens=1000, max_cost_usd=Decimal("1"), max_calls=10, max_seconds=60.0
)


def _claim(text: str) -> Claim:
    return Claim(
        id=uuid4(),
        investigation_id=uuid4(),
        text=text,
        claim_type="capability",
    )


def _rel(claim: Claim, evidence_id, kind: RelationshipType) -> EvidenceRelationship:
    return EvidenceRelationship(
        claim_id=claim.id,
        evidence_id=evidence_id,
        relationship_type=kind,
        explanation="quoted part",
        verification_method=VerificationMethod.RULE,
        verification_status=VerificationStatus.SUPPORTED
        if kind is RelationshipType.SUPPORTS
        else VerificationStatus.CONTRADICTED,
    )


class Pending:
    """A paused run: one conflict on `claim`, judged on a supporting and a contradicting
    passage. Helpers build the state the decision rules read."""

    def __init__(self) -> None:
        self.claim = _claim("Tool X supports JSON.")
        self.supporting = uuid4()
        self.contradicting = uuid4()
        self.request = ReviewRequest(
            key=conflict_key(self.claim.id),
            reason=ReviewReason.CONFLICT,
            claim_id=self.claim.id,
            claim_text=self.claim.text,
            candidates=(
                ReviewCandidate(
                    evidence_id=self.supporting,
                    relationship_type=RelationshipType.SUPPORTS,
                    verification_status=VerificationStatus.SUPPORTED,
                    explanation="quoted part",
                ),
                ReviewCandidate(
                    evidence_id=self.contradicting,
                    relationship_type=RelationshipType.CONTRADICTS,
                    verification_status=VerificationStatus.CONTRADICTED,
                    explanation="quoted part",
                ),
            ),
        )

    def state(self, search_limit_used: int = 0) -> InvestigationState:
        state = initial_state(
            investigation_id=uuid4(),
            session_id=uuid4(),
            query="q",
            limits=LIMITS,
            iteration_limit=3,
            review=True,
        )
        state["claims"] = [self.claim]
        state["relationships"] = [
            _rel(self.claim, self.supporting, RelationshipType.SUPPORTS),
            _rel(self.claim, self.contradicting, RelationshipType.CONTRADICTS),
        ]
        state["review_request"] = self.request
        state["review_searches"] = search_limit_used
        state["iteration"] = 1
        return state


def _apply(state: InvestigationState, *actions, limit: int = 2) -> InvestigationState:
    return apply_decision(
        state,
        list(actions),
        session_id=uuid4(),
        at=AT,
        search_limit=limit,
    )


def test_a_decision_needs_a_pending_request() -> None:
    state = Pending().state()
    state["review_request"] = None

    with pytest.raises(DecisionRefused, match="not waiting"):
        _apply(state, ConfirmClaim(claim_id=Pending().claim.id))


def test_evidence_must_be_a_candidate_of_this_run() -> None:
    pending = Pending()

    with pytest.raises(DecisionRefused, match="not a candidate"):
        _apply(
            pending.state(),
            DropEvidence(claim_id=pending.claim.id, evidence_id=uuid4()),
        )


def test_evidence_can_only_be_chosen_for_the_claim_under_review() -> None:
    pending = Pending()
    other = _claim("another claim")

    with pytest.raises(DecisionRefused, match="under review"):
        _apply(
            pending.state(),
            SelectEvidence(claim_id=other.id, evidence_id=pending.supporting),
        )


def test_a_claim_outside_the_run_cannot_be_confirmed_or_searched() -> None:
    pending = Pending()

    with pytest.raises(DecisionRefused, match="not part of this run"):
        _apply(pending.state(), ConfirmClaim(claim_id=uuid4()))


def test_an_open_question_cannot_be_confirmed() -> None:
    pending = Pending()
    state = pending.state()
    state["questions"] = [pending.claim]

    with pytest.raises(DecisionRefused, match="open question"):
        _apply(state, ConfirmClaim(claim_id=pending.claim.id))


def test_drop_removes_the_passage_from_the_claim_and_records_it() -> None:
    pending = Pending()
    state = pending.state()

    updated = _apply(
        state,
        DropEvidence(claim_id=pending.claim.id, evidence_id=pending.contradicting),
    )

    assert [r.evidence_id for r in updated["relationships"]] == [pending.supporting]
    assert updated["dropped"] == [(pending.claim.id, pending.contradicting)]
    assert updated["resume_at"] == "verify"
    assert updated["review_request"] is None
    assert pending.request.key in updated["reviewed"]
    # The input is not changed.
    assert len(state["relationships"]) == 2


def test_select_queues_an_unjudged_passage_and_leaves_judged_ones_alone() -> None:
    pending = Pending()
    unjudged = uuid4()
    pending.request = ReviewRequest(
        key=pending.request.key,
        reason=ReviewReason.CONFLICT,
        claim_id=pending.claim.id,
        claim_text=pending.claim.text,
        candidates=(
            *pending.request.candidates,
            ReviewCandidate(
                evidence_id=unjudged,
                relationship_type=RelationshipType.DOES_NOT_ADDRESS,
                verification_status=VerificationStatus.PENDING,
                explanation="not judged yet",
            ),
        ),
    )

    queued = _apply(
        pending.state(),
        SelectEvidence(claim_id=pending.claim.id, evidence_id=unjudged),
    )
    judged = _apply(
        pending.state(),
        SelectEvidence(claim_id=pending.claim.id, evidence_id=pending.contradicting),
    )

    assert queued["retrieved"] == [(pending.claim.id, unjudged)]
    assert queued["resume_at"] == "verify"
    assert judged["retrieved"] == []
    assert judged["resume_at"] == "assess"


def test_select_never_changes_a_verdict() -> None:
    pending = Pending()

    updated = _apply(
        pending.state(),
        SelectEvidence(claim_id=pending.claim.id, evidence_id=pending.contradicting),
    )

    kinds = {r.evidence_id: r.relationship_type for r in updated["relationships"]}
    assert kinds[pending.contradicting] is RelationshipType.CONTRADICTS


def test_confirm_marks_the_claim_and_resolves_the_point() -> None:
    pending = Pending()

    updated = _apply(pending.state(), ConfirmClaim(claim_id=pending.claim.id))

    assert updated["confirmed"] == [pending.claim.id]
    assert pending.request.key in updated["reviewed"]
    assert updated["review_enabled"] is True


def test_search_carries_a_stripped_hint_and_counts_against_the_limit() -> None:
    pending = Pending()

    updated = _apply(
        pending.state(),
        RequestSearch(claim_id=pending.claim.id, hint="  release notes  "),
    )

    assert updated["search_requested"] == [(pending.claim.id, "release notes")]
    assert updated["review_searches"] == 1
    assert updated["resume_at"] == "plan"
    assert updated["review_enabled"] is True


def test_search_past_the_limit_is_refused_and_changes_nothing() -> None:
    pending = Pending()
    state = pending.state(search_limit_used=2)

    with pytest.raises(DecisionRefused, match="search limit"):
        _apply(state, RequestSearch(claim_id=pending.claim.id), limit=2)
    assert state["review_searches"] == 2


def test_the_last_allowed_search_ends_further_review() -> None:
    pending = Pending()

    updated = _apply(
        pending.state(search_limit_used=1),
        RequestSearch(claim_id=pending.claim.id),
        limit=2,
    )

    assert updated["review_searches"] == 2
    assert updated["review_enabled"] is False


def test_each_decision_is_a_human_trace_event_with_session_and_time() -> None:
    pending = Pending()
    session_id = uuid4()

    updated = apply_decision(
        pending.state(),
        [ConfirmClaim(claim_id=pending.claim.id)],
        session_id=session_id,
        at=AT,
        search_limit=2,
    )

    event = updated["trace"][-1]
    assert event.stage is Stage.REVIEW
    assert event.decision["actor"] == "human"
    assert event.decision["session_id"] == str(session_id)
    assert event.decision["at"] == AT.isoformat()
    assert event.decision["resolves"] == pending.request.key


def test_a_decision_has_between_one_and_ten_actions() -> None:
    pending = Pending()

    with pytest.raises(DecisionRefused, match="actions"):
        _apply(pending.state())
