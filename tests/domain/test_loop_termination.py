from uuid import uuid4

from hypothesis import given
from hypothesis import strategies as st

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


@given(
    limit=st.integers(min_value=1, max_value=8),
    statuses=st.lists(st.sampled_from(VerificationStatus), min_size=1, max_size=4),
    new_sources=st.lists(
        st.one_of(st.none(), st.integers(0, 3)), min_size=9, max_size=9
    ),
    budget_exhausted=st.booleans(),
)
def test_loop_always_stops_within_the_iteration_limit(
    limit: int,
    statuses: list[VerificationStatus],
    new_sources: list[int | None],
    budget_exhausted: bool,
) -> None:
    """Each round, the orchestrator asks the rule whether to continue.

    Whatever the claim states, round results and budget, the rule must return
    a stop decision no later than round `limit`.
    """
    claims = tuple(
        ClaimState(
            claim_id=uuid4(),
            status=status,
            temporal=TemporalAssessment(
                status=TemporalStatus.WITHIN_SCOPE, age_days=1, reason="test"
            ),
        )
        for status in statuses
    )
    draft = DraftCheck(all_citations_verified=True, addresses_all_claims=True)

    stopped_at: int | None = None
    for round_index in range(limit + 1):
        last_round = new_sources[round_index - 1] if round_index > 0 else None
        state = SufficiencyState(
            claims=claims,
            draft=draft,
            loop=LoopState(
                iterations_used=round_index,
                iteration_limit=limit,
                budget_exhausted=budget_exhausted,
                new_sources_last_round=last_round,
            ),
        )
        decision = assess_sufficiency(state)
        if decision.outcome is not Outcome.CONTINUE:
            stopped_at = round_index
            break

    assert stopped_at is not None
    assert stopped_at <= limit
