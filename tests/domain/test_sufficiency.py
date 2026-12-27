from uuid import uuid4

from substantiate.domain.enums import VerificationStatus
from substantiate.domain.sufficiency import (
    ClaimState,
    DraftCheck,
    LoopState,
    Outcome,
    SufficiencyState,
    assess_sufficiency,
)
from substantiate.domain.temporal import TemporalAssessment, TemporalStatus


def _temporal(
    status: TemporalStatus = TemporalStatus.WITHIN_SCOPE, age: int | None = 5
) -> TemporalAssessment:
    return TemporalAssessment(status=status, age_days=age, reason="test")


def _claim(**overrides: object) -> ClaimState:
    data: dict[str, object] = {
        "claim_id": uuid4(),
        "status": VerificationStatus.SUPPORTED,
        "corroborating_sources": 2,
        "required_sources": 2,
        "temporal": _temporal(),
    }
    data.update(overrides)
    return ClaimState.model_validate(data)


def _draft(**overrides: object) -> DraftCheck:
    data: dict[str, object] = {
        "all_citations_verified": True,
        "addresses_all_claims": True,
    }
    data.update(overrides)
    return DraftCheck.model_validate(data)


def _loop(**overrides: object) -> LoopState:
    data: dict[str, object] = {"iterations_used": 1, "iteration_limit": 5}
    data.update(overrides)
    return LoopState.model_validate(data)


def _state(
    claims: list[ClaimState] | None = None,
    draft: DraftCheck | None = None,
    loop: LoopState | None = None,
) -> SufficiencyState:
    return SufficiencyState(
        claims=tuple(claims if claims is not None else [_claim()]),
        draft=draft or _draft(),
        loop=loop or _loop(new_sources_last_round=3),
    )


def test_all_conditions_met_is_sufficient() -> None:
    decision = assess_sufficiency(_state())

    assert decision.outcome is Outcome.SUFFICIENT
    assert decision.gaps == ()


def test_no_claims_is_never_sufficient() -> None:
    decision = assess_sufficiency(_state(claims=[]))

    assert decision.outcome is not Outcome.SUFFICIENT
    assert "no claims" in decision.gaps[0]


# Condition 1: every claim has a terminal status.


def test_condition_1_pending_claim_blocks() -> None:
    decision = assess_sufficiency(
        _state(claims=[_claim(status=VerificationStatus.PENDING)])
    )

    assert "not verified yet" in decision.gaps[0]


def test_condition_1_insufficient_needs_one_retry_first() -> None:
    blocked = assess_sufficiency(
        _state(claims=[_claim(status=VerificationStatus.INSUFFICIENT, retried=False)])
    )
    accepted = assess_sufficiency(
        _state(claims=[_claim(status=VerificationStatus.INSUFFICIENT, retried=True)])
    )

    assert "retry before accepting" in blocked.gaps[0]
    assert accepted.outcome is Outcome.SUFFICIENT


# Condition 2: required evidence type and independent corroboration.


def test_condition_2_too_few_independent_sources_blocks() -> None:
    decision = assess_sufficiency(
        _state(claims=[_claim(corroborating_sources=1, required_sources=2)])
    )

    assert "needs 2 independent sources, has 1" in decision.gaps[0]


def test_condition_2_missing_required_modality_blocks() -> None:
    decision = assess_sufficiency(
        _state(claims=[_claim(required_modalities_found=False)])
    )

    assert "required evidence type missing" in decision.gaps[0]


# Condition 3: a contradiction must be explained or investigated.


def test_condition_3_unexplained_contradiction_blocks() -> None:
    decision = assess_sufficiency(
        _state(claims=[_claim(status=VerificationStatus.CONTRADICTED)])
    )

    assert "unexplained and not investigated" in decision.gaps[0]


def test_condition_3_explained_or_investigated_contradiction_passes() -> None:
    explained = _claim(
        status=VerificationStatus.CONTRADICTED, contradiction_explained=True
    )
    investigated = _claim(
        status=VerificationStatus.CONTRADICTED, investigation_attempted=True
    )

    assert assess_sufficiency(_state(claims=[explained])).gaps == ()
    assert assess_sufficiency(_state(claims=[investigated])).gaps == ()


# Condition 4: temporal requirement met, or evidence age disclosed.


def test_condition_4_undated_evidence_blocks() -> None:
    undated = _temporal(TemporalStatus.UNDATED, age=None)

    decision = assess_sufficiency(_state(claims=[_claim(temporal=undated)]))

    assert "evidence date unknown" in decision.gaps[0]


def test_condition_4_outdated_but_disclosed_passes_this_condition() -> None:
    outdated = _temporal(TemporalStatus.OUTDATED, age=900)

    decision = assess_sufficiency(_state(claims=[_claim(temporal=outdated)]))

    assert decision.outcome is Outcome.SUFFICIENT


# Condition 5: draft built from verified evidence and addressing every claim.


def test_condition_5_unverified_citation_blocks() -> None:
    decision = assess_sufficiency(_state(draft=_draft(all_citations_verified=False)))

    assert "a citation is not verified" in decision.gaps[0]


def test_condition_5_draft_missing_a_claim_blocks() -> None:
    decision = assess_sufficiency(_state(draft=_draft(addresses_all_claims=False)))

    assert "does not address every query claim" in decision.gaps[0]


def test_condition_5_advisory_no_blocks_but_yes_alone_does_not_allow() -> None:
    blocked = assess_sufficiency(_state(draft=_draft(advisory_passed=False)))
    failing_rule_plus_yes = assess_sufficiency(
        _state(
            claims=[_claim(corroborating_sources=0, required_sources=1)],
            draft=_draft(advisory_passed=True),
        )
    )

    assert "advisory check" in blocked.gaps[0]
    assert failing_rule_plus_yes.outcome is not Outcome.SUFFICIENT


# Stalled stop and continue.


def test_stalled_when_last_round_found_no_new_sources() -> None:
    decision = assess_sufficiency(
        _state(
            claims=[_claim(corroborating_sources=1, required_sources=2)],
            loop=_loop(new_sources_last_round=0),
        )
    )

    assert decision.outcome is Outcome.STALLED


def test_no_new_sources_does_not_stall_while_pairs_await_verification() -> None:
    decision = assess_sufficiency(
        _state(
            claims=[_claim(corroborating_sources=1, required_sources=2)],
            loop=_loop(iterations_used=1, new_sources_last_round=0, unverified_pairs=3),
        )
    )

    assert decision.outcome is Outcome.CONTINUE


def test_stalled_when_iteration_limit_is_spent() -> None:
    decision = assess_sufficiency(
        _state(
            claims=[_claim(corroborating_sources=1, required_sources=2)],
            loop=_loop(iterations_used=5, iteration_limit=5, new_sources_last_round=4),
        )
    )

    assert decision.outcome is Outcome.STALLED


def test_stalled_when_budget_is_spent() -> None:
    decision = assess_sufficiency(
        _state(
            claims=[_claim(corroborating_sources=1, required_sources=2)],
            loop=_loop(budget_exhausted=True, new_sources_last_round=4),
        )
    )

    assert decision.outcome is Outcome.STALLED


def test_continue_when_gaps_remain_and_limits_are_not_reached() -> None:
    decision = assess_sufficiency(
        _state(
            claims=[_claim(corroborating_sources=1, required_sources=2)],
            loop=_loop(iterations_used=1, new_sources_last_round=4),
        )
    )

    assert decision.outcome is Outcome.CONTINUE
    assert len(decision.gaps) == 1


def test_first_round_cannot_stall_on_no_progress() -> None:
    decision = assess_sufficiency(
        _state(
            claims=[_claim(corroborating_sources=0, required_sources=1)],
            loop=_loop(new_sources_last_round=None),
        )
    )

    assert decision.outcome is Outcome.CONTINUE


def test_gap_for_each_failing_claim_names_the_claim() -> None:
    first, second = uuid4(), uuid4()
    decision = assess_sufficiency(
        _state(
            claims=[
                _claim(claim_id=first, status=VerificationStatus.PENDING),
                _claim(claim_id=second, status=VerificationStatus.PENDING),
            ]
        )
    )

    assert decision.gaps == (
        f"{first}: not verified yet",
        f"{second}: not verified yet",
    )


def test_unanswered_question_keeps_the_run_going() -> None:
    answered = _claim()
    unanswered = _claim(status=VerificationStatus.PENDING)

    decision = assess_sufficiency(_state(claims=[answered, unanswered]))

    assert decision.outcome is Outcome.CONTINUE
    assert str(unanswered.claim_id) in decision.gaps[0]
    assert all(str(answered.claim_id) not in gap for gap in decision.gaps)


def test_a_reviewer_confirmed_claim_with_no_support_ends_the_loop() -> None:
    # Confirmation holds the loop open no longer (ADR 0018). It cannot make the claim
    # supported: the status in the answer is computed without the flag.
    unsupported = _claim(
        status=VerificationStatus.INSUFFICIENT,
        corroborating_sources=0,
        reviewer_confirmed=True,
    )

    decision = assess_sufficiency(_state(claims=[unsupported]))

    assert decision.outcome is Outcome.SUFFICIENT


def test_without_confirmation_the_same_claim_is_not_sufficient() -> None:
    unsupported = _claim(
        status=VerificationStatus.INSUFFICIENT, corroborating_sources=0
    )

    decision = assess_sufficiency(_state(claims=[unsupported]))

    assert decision.outcome is not Outcome.SUFFICIENT
