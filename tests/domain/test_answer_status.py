from uuid import uuid4

import pytest

from substantiate.domain.answer_status import answer_status
from substantiate.domain.enums import AnswerStatus, VerificationStatus
from substantiate.domain.sufficiency import (
    ClaimState,
    Decision,
    DraftCheck,
    LoopState,
    Outcome,
    SufficiencyState,
    assess_sufficiency,
)
from substantiate.domain.temporal import TemporalAssessment, TemporalStatus


def _claim(
    status: VerificationStatus = VerificationStatus.SUPPORTED,
    temporal: TemporalStatus = TemporalStatus.WITHIN_SCOPE,
    credible: bool = True,
) -> ClaimState:
    return ClaimState(
        claim_id=uuid4(),
        status=status,
        temporal=TemporalAssessment(status=temporal, age_days=3, reason="test"),
        has_credible_support=credible,
    )


def _state(*claims: ClaimState) -> SufficiencyState:
    return SufficiencyState(
        claims=claims,
        draft=DraftCheck(all_citations_verified=True, addresses_all_claims=True),
        loop=LoopState(iterations_used=1, iteration_limit=5),
    )


SUFFICIENT = Decision(outcome=Outcome.SUFFICIENT, gaps=())
STALLED = Decision(outcome=Outcome.STALLED, gaps=("claim: still open",))


@pytest.mark.parametrize(
    ("state", "decision", "expected"),
    [
        (_state(_claim()), SUFFICIENT, AnswerStatus.STRONG),
        (_state(_claim()), STALLED, AnswerStatus.LIMITED),
        (
            _state(_claim(), _claim(status=VerificationStatus.PARTIALLY_SUPPORTED)),
            SUFFICIENT,
            AnswerStatus.LIMITED,
        ),
        (
            _state(_claim(status=VerificationStatus.CONTRADICTED)),
            STALLED,
            AnswerStatus.CONTRADICTORY,
        ),
        (
            _state(_claim(temporal=TemporalStatus.OUTDATED)),
            STALLED,
            AnswerStatus.OUTDATED,
        ),
        (
            _state(_claim(temporal=TemporalStatus.OUTSIDE_SCOPE)),
            SUFFICIENT,
            AnswerStatus.OUTDATED,
        ),
        (_state(_claim(status=VerificationStatus.PENDING)), STALLED, AnswerStatus.NONE),
        (_state(), STALLED, AnswerStatus.NONE),
        (_state(_claim(credible=False)), SUFFICIENT, AnswerStatus.UNRELIABLE),
        (
            _state(_claim(status=VerificationStatus.INSUFFICIENT), _claim()),
            STALLED,
            AnswerStatus.INSUFFICIENT,
        ),
    ],
)
def test_one_fixture_per_status(
    state: SufficiencyState, decision: Decision, expected: AnswerStatus
) -> None:
    assert answer_status(state, decision) is expected


def test_contradictory_takes_precedence_over_outdated() -> None:
    state = _state(
        _claim(status=VerificationStatus.CONTRADICTED),
        _claim(temporal=TemporalStatus.OUTDATED),
    )

    assert answer_status(state, STALLED) is AnswerStatus.CONTRADICTORY


def test_question_answered_by_one_lineage_is_limited() -> None:
    claim = ClaimState(
        claim_id=uuid4(),
        status=VerificationStatus.SUPPORTED,
        corroborating_sources=1,
        required_sources=2,
        temporal=TemporalAssessment(
            status=TemporalStatus.WITHIN_SCOPE, age_days=3, reason="test"
        ),
        has_credible_support=True,
    )
    state = _state(claim)

    decision = assess_sufficiency(state)

    assert decision.outcome is not Outcome.SUFFICIENT
    assert answer_status(state, decision) is AnswerStatus.LIMITED
