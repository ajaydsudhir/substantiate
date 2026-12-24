from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from substantiate.domain.budget import Budget, BudgetExceeded, Limits, Usage

LIMITS = Limits(
    max_tokens=1000, max_cost_usd=Decimal("0.05"), max_calls=3, max_seconds=60
)


def test_charge_within_limits_returns_new_budget_with_totals() -> None:
    budget = Budget(limits=LIMITS)

    after = budget.charge(
        Usage(tokens=400, cost_usd=Decimal("0.01"), calls=1, seconds=2)
    )

    assert after.spent.tokens == 400
    assert budget.spent.tokens == 0  # original is unchanged


@pytest.mark.parametrize(
    ("usage", "dimension"),
    [
        (Usage(tokens=1001), "tokens"),
        (Usage(cost_usd=Decimal("0.051")), "cost_usd"),
        (Usage(calls=4), "calls"),
        (Usage(seconds=61), "seconds"),
    ],
)
def test_each_dimension_is_enforced(usage: Usage, dimension: str) -> None:
    with pytest.raises(BudgetExceeded) as excinfo:
        Budget(limits=LIMITS).charge(usage)

    assert excinfo.value.dimension == dimension


def test_landing_exactly_on_limit_is_allowed() -> None:
    after = Budget(limits=LIMITS).charge(Usage(tokens=1000, calls=3))

    assert after.spent.tokens == 1000


@given(
    steps=st.lists(
        st.builds(
            Usage,
            tokens=st.integers(min_value=0, max_value=400),
            cost_usd=st.decimals(min_value=0, max_value=Decimal("0.03"), places=4),
            calls=st.integers(min_value=0, max_value=2),
            seconds=st.floats(min_value=0, max_value=30, allow_nan=False),
        ),
        max_size=30,
    )
)
def test_spending_never_exceeds_a_limit_unnoticed(steps: list[Usage]) -> None:
    budget = Budget(limits=LIMITS)

    for usage in steps:
        try:
            budget = budget.charge(usage)
        except BudgetExceeded:
            # The refused charge must really cross a limit.
            total = budget.spent + usage
            assert (
                total.tokens > LIMITS.max_tokens
                or total.cost_usd > LIMITS.max_cost_usd
                or total.calls > LIMITS.max_calls
                or total.seconds > LIMITS.max_seconds
            )
            return
        # Every accepted state stays within every limit.
        assert budget.spent.tokens <= LIMITS.max_tokens
        assert budget.spent.cost_usd <= LIMITS.max_cost_usd
        assert budget.spent.calls <= LIMITS.max_calls
        assert budget.spent.seconds <= LIMITS.max_seconds


def test_check_refuses_without_recording_anything() -> None:
    budget = Budget(limits=LIMITS)

    with pytest.raises(BudgetExceeded) as excinfo:
        budget.check(Usage(tokens=1001))

    assert excinfo.value.budget == budget
    assert budget.spent.tokens == 0


def test_charge_over_the_limit_keeps_the_usage_on_the_error() -> None:
    with pytest.raises(BudgetExceeded) as excinfo:
        Budget(limits=LIMITS).charge(Usage(tokens=1001))

    assert excinfo.value.budget is not None
    assert excinfo.value.budget.spent.tokens == 1001
