"""The time gate: past its deadline no new search starts, and the run answers with the
evidence it has. A run without the gate is unchanged."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from substantiate.domain.budget import Limits
from substantiate.domain.claims import Claim
from substantiate.domain.enums import VerificationStatus
from substantiate.orchestration import assess, contradiction, dispatch
from substantiate.orchestration.assess import (
    ANSWER_NODE,
    assess_node,
    route_after_assess,
)
from substantiate.orchestration.state import (
    InvestigationState,
    initial_state,
    time_gate_expired,
)

TODAY = date(2026, 12, 1)
QUERY = "does tool X support JSON output"
NOW = 1_000_000.0


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> dict[str, float]:
    """Pins time.time() for the orchestration modules; pytest restores it afterwards."""
    box = {"now": NOW}
    monkeypatch.setattr(assess.time, "time", lambda: box["now"])
    return box


def _state(*, deadline: float | None) -> InvestigationState:
    state = initial_state(
        investigation_id=uuid4(),
        session_id=uuid4(),
        query=QUERY,
        limits=Limits(
            max_tokens=1_000_000,
            max_cost_usd=Decimal("10"),
            max_calls=500,
            max_seconds=1000.0,
        ),
        iteration_limit=3,
        gate_deadline=deadline,
    )
    state["claims"] = [
        Claim(
            id=uuid4(),
            investigation_id=uuid4(),
            text=QUERY,
            claim_type="capability",
            verification_status=VerificationStatus.PENDING,
        )
    ]
    state["iteration"] = 1
    # Progress this round: without the gate the loop would plan another round.
    state["new_sources"] = 2
    state["relationships"] = []
    state["sources"] = {}
    state["investigated"] = []
    return state


def _assess(state: InvestigationState) -> dict:
    return assess_node(None, today=lambda: TODAY)(state)


def test_gate_is_off_without_a_deadline() -> None:
    assert time_gate_expired(_state(deadline=None), now=NOW + 10_000) is False


def test_gate_expires_at_its_deadline_not_before() -> None:
    state = _state(deadline=NOW + 300)
    assert time_gate_expired(state, now=NOW + 299.9) is False
    assert time_gate_expired(state, now=NOW + 300) is True


def test_open_gate_keeps_the_loop_going(clock: dict[str, float]) -> None:
    state = _state(deadline=NOW + 300)
    update = _assess(state)

    assert update["outcome"] == "continue"
    (event,) = update["trace"]
    assert event.decision["time_gate"] is False


def test_expired_gate_stops_an_open_loop_as_stalled_and_answers(
    clock: dict[str, float],
) -> None:
    state = _state(deadline=NOW - 1)
    update = _assess(state)

    assert update["outcome"] == "stalled"
    assert update["stale"] == []
    (event,) = update["trace"]
    assert event.decision["time_gate"] is True
    assert route_after_assess({**state, **update}) == ANSWER_NODE


def test_expired_gate_blocks_new_search_rounds_at_dispatch(
    clock: dict[str, float],
) -> None:
    state = _state(deadline=NOW - 1)
    route = dispatch.dispatch_for(frozenset({"scout"}))
    assert route(state) == dispatch.ASSESS_NODE


def test_expired_gate_skips_contradiction_investigation(
    clock: dict[str, float],
) -> None:
    state = _state(deadline=NOW - 1)
    state["outcome"] = "stalled"
    assert contradiction.route_after_investigation_check(state) == ANSWER_NODE
