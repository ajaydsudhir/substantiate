from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from langgraph.graph import END, START, StateGraph

from substantiate.domain.budget import Limits, Usage
from substantiate.domain.investigation import (
    EvidenceBundle,
    Investigation,
    InvestigationStatus,
)
from substantiate.orchestration.state import (
    BudgetExhausted,
    InvestigationState,
    initial_state,
    investigation_from_state,
    remaining,
)


def _limits() -> Limits:
    return Limits(
        max_tokens=10_000,
        max_cost_usd=Decimal("10"),
        max_calls=100,
        max_seconds=1000.0,
    )


def _state(**overrides: Any) -> InvestigationState:
    values: dict[str, Any] = {
        "investigation_id": uuid4(),
        "session_id": uuid4(),
        "query": "does tool X support JSON",
        "limits": _limits(),
        "iteration_limit": 3,
    }
    values.update(overrides)
    return initial_state(**values)


def test_initial_state_starts_empty_and_round_zero() -> None:
    state = _state()
    assert state["iteration"] == 0
    assert state["claims"] == []
    assert state["iteration_limit"] == 3


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"iteration_limit": 0}, "iteration_limit"),
        ({"query": "   "}, "blank"),
    ],
)
def test_initial_state_refuses_invalid_input(overrides, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        _state(**overrides)


def test_remaining_budget_is_split_and_starts_at_zero_spend() -> None:
    state = _state()
    state["spent"] = Usage(calls=10, cost_usd=Decimal("2"))

    whole = remaining(state)
    assert whole.limits.max_calls == 90
    assert whole.limits.max_cost_usd == Decimal("8")
    assert whole.spent == Usage()

    share = remaining(state, parts=3)
    assert share.limits.max_calls == 30


def test_exhausted_budget_is_refused_not_zero_limits() -> None:
    state = _state()
    state["spent"] = Usage(calls=100)
    with pytest.raises(BudgetExhausted):
        remaining(state)


def test_parallel_writes_to_list_keys_are_appended_not_replaced() -> None:
    investigation_id = uuid4()

    def bundle(worker: str) -> dict:
        return {
            "bundles": [
                EvidenceBundle(
                    investigation_id=investigation_id,
                    worker=worker,
                    evidence_ids=(uuid4(),),
                    rationale="r",
                )
            ],
            "gaps": [f"{worker} gap"],
            "spent": Usage(calls=1),
        }

    # ty 1.x falsely rejects plain TypedDict states; see spikes/langgraph_worker.py.
    graph = StateGraph(InvestigationState)  # ty: ignore[invalid-argument-type]
    graph.add_node("web", lambda state: bundle("web"))
    graph.add_node("scholarly", lambda state: bundle("scholarly"))
    graph.add_node("join", lambda state: {})
    graph.add_edge(START, "web")
    graph.add_edge(START, "scholarly")
    graph.add_edge(["web", "scholarly"], "join")
    graph.add_edge("join", END)

    result = graph.compile().invoke(_state(investigation_id=investigation_id))

    assert {b.worker for b in result["bundles"]} == {"web", "scholarly"}
    assert sorted(result["gaps"]) == ["scholarly gap", "web gap"]
    assert result["spent"].calls == 2


def test_claims_key_is_replaced_by_the_last_write() -> None:
    # ty 1.x falsely rejects plain TypedDict states; see spikes/langgraph_worker.py.
    graph = StateGraph(InvestigationState)  # ty: ignore[invalid-argument-type]
    graph.add_node("first", lambda state: {"claims": []})
    graph.add_node("second", lambda state: {"iteration": 1})
    graph.add_edge(START, "first")
    graph.add_edge("first", "second")
    graph.add_edge("second", END)

    result = graph.compile().invoke(_state())
    assert result["iteration"] == 1
    assert result["claims"] == []


def test_investigation_maps_from_state_with_timezone_required() -> None:
    state = _state()
    created = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    investigation = investigation_from_state(
        state, created_at=created, status=InvestigationStatus.RUNNING
    )
    assert isinstance(investigation, Investigation)
    assert investigation.id == state["investigation_id"]
    assert investigation.query == state["query"]

    with pytest.raises(ValueError, match="timezone"):
        investigation_from_state(
            state,
            created_at=datetime(2026, 12, 1, 9, 0),
            status=InvestigationStatus.RUNNING,
        )
