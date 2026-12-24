"""Daily spending cap: admission reserves each open run at its per-run cap."""

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from substantiate.domain.budget import day_has_room

RUN = Decimal("0.50")
DAY = Decimal("5.00")


def test_empty_day_admits_a_run() -> None:
    assert day_has_room(
        spent_usd=Decimal(0), open_runs=0, run_cap_usd=RUN, daily_cap_usd=DAY
    )


def test_open_runs_count_at_their_full_cap() -> None:
    def room(open_runs: int) -> bool:
        return day_has_room(
            spent_usd=Decimal(0),
            open_runs=open_runs,
            run_cap_usd=RUN,
            daily_cap_usd=DAY,
        )

    assert room(9)  # 4.50 reserved, a tenth run brings it to exactly 5.00
    assert not room(10)  # 5.00 reserved, an eleventh would pass the cap


def test_answered_spend_counts_at_what_was_spent() -> None:
    assert day_has_room(
        spent_usd=Decimal("4.00"), open_runs=0, run_cap_usd=RUN, daily_cap_usd=DAY
    )
    assert not day_has_room(
        spent_usd=Decimal("4.51"), open_runs=0, run_cap_usd=RUN, daily_cap_usd=DAY
    )


@pytest.mark.parametrize("cap", [Decimal(0), Decimal("-1")])
def test_non_positive_caps_are_refused(cap: Decimal) -> None:
    with pytest.raises(ValueError):
        day_has_room(
            spent_usd=Decimal(0), open_runs=0, run_cap_usd=cap, daily_cap_usd=DAY
        )
    with pytest.raises(ValueError):
        day_has_room(
            spent_usd=Decimal(0), open_runs=0, run_cap_usd=RUN, daily_cap_usd=cap
        )


@given(
    actual=st.lists(
        st.decimals(min_value=0, max_value=RUN, places=4), min_size=0, max_size=60
    ),
    arrivals=st.lists(st.booleans(), min_size=0, max_size=60),
)
def test_commitments_never_pass_the_daily_cap(
    actual: list[Decimal], arrivals: list[bool]
) -> None:
    """Interleaved admissions and completions never pass the daily cap."""
    spent = Decimal(0)
    open_runs = 0
    pending = iter(actual)
    for arrive in arrivals:
        if arrive and day_has_room(
            spent_usd=spent, open_runs=open_runs, run_cap_usd=RUN, daily_cap_usd=DAY
        ):
            open_runs += 1
        elif not arrive and open_runs > 0:
            spend = next(pending, Decimal(0))
            spent += spend
            open_runs -= 1
        assert spent + RUN * open_runs <= DAY
