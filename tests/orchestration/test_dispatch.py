from decimal import Decimal
from typing import Any
from uuid import uuid4

from langgraph.graph import END, START, StateGraph

from substantiate.agents.interfaces import SearchReason
from substantiate.domain.budget import Limits, Usage
from substantiate.domain.claims import Claim, RequiredEvidence
from substantiate.domain.enums import Modality, VerificationStatus
from substantiate.domain.investigation import Stage
from substantiate.orchestration.dispatch import (
    ASSESS_NODE,
    SCOUT_NODE,
    VISUAL_NODE,
    dispatch,
    dispatch_for,
    open_claims,
    plan_node,
    workers_for,
)
from substantiate.orchestration.state import InvestigationState, initial_state

TEXT_ONLY = RequiredEvidence(modalities=frozenset({Modality.TEXT}))
WITH_TABLE = RequiredEvidence(
    modalities=frozenset({Modality.TEXT, Modality.TABLE}), min_independent_sources=2
)


def _claim(
    text: str,
    *,
    required: RequiredEvidence = TEXT_ONLY,
    status: VerificationStatus = VerificationStatus.PENDING,
) -> Claim:
    return Claim(
        id=uuid4(),
        investigation_id=uuid4(),
        text=text,
        claim_type="capability",
        required_evidence=required,
        verification_status=status,
    )


def _state(*claims: Claim, spent: Usage | None = None) -> InvestigationState:
    state = initial_state(
        investigation_id=uuid4(),
        session_id=uuid4(),
        query="q",
        limits=Limits(
            max_tokens=100_000,
            max_cost_usd=Decimal("10"),
            max_calls=100,
            max_seconds=1000.0,
        ),
        iteration_limit=3,
    )
    state["claims"] = list(claims)
    if spent is not None:
        state["spent"] = spent
    return state


def test_every_claim_goes_to_the_multimodal_worker() -> None:
    # Stored figures and web images can substantiate any claim, so no claim skips it.
    all_workers = ("scout", "reader")
    assert workers_for(_claim("text")) == all_workers
    assert workers_for(_claim("table", required=WITH_TABLE)) == all_workers


def test_open_claims_are_pending_or_awaiting_retry_only() -> None:
    pending = _claim("a")
    insufficient = _claim("b", status=VerificationStatus.INSUFFICIENT)
    supported = _claim("c", status=VerificationStatus.SUPPORTED)
    contradicted = _claim("d", status=VerificationStatus.CONTRADICTED)
    opened = open_claims(_state(pending, insufficient, supported, contradicted), 2)
    assert [c.text for c in opened] == ["a", "b"]


def test_insufficient_claim_is_searched_in_the_retry_round_only() -> None:
    # Regression: an insufficient claim was searched in every round, not in the
    # retry round only. Round 1 also takes it, for a verdict reused from an earlier run.
    pending = _claim("a")
    insufficient = _claim("b", status=VerificationStatus.INSUFFICIENT)
    state = _state(pending, insufficient)

    assert [c.text for c in open_claims(state, 1)] == ["a", "b"]
    assert [c.text for c in open_claims(state, 2)] == ["a", "b"]
    assert [c.text for c in open_claims(state, 3)] == ["a"]


def test_plan_resets_new_sources_for_the_round() -> None:
    state = _state(_claim("a"))
    state["new_sources"] = 4  # what the last round found

    assert plan_node(state)["new_sources"] == 0


def test_plan_counts_the_round_and_records_open_claims() -> None:
    state = _state(_claim("a"))
    update = plan_node(state)

    assert update["iteration"] == 1
    (event,) = update["trace"]
    assert event.stage is Stage.PLAN
    assert event.decision["open_claims"] == [str(state["claims"][0].id)]


def test_dispatch_sends_one_task_per_claim_and_worker_with_a_share() -> None:
    text = _claim("text")
    table = _claim("table", required=WITH_TABLE)
    sends = dispatch(_state(text, table))

    assert isinstance(sends, list)
    assert [s.node for s in sends] == ["scout", "reader", "scout", "reader"]
    # Four pairs share the 100-call limit evenly: 25 calls each.
    assert all(s.arg["budget"].limits.max_calls == 25 for s in sends)
    assert sends[0].arg["claim"] is text


def test_dispatch_goes_to_assess_when_no_claim_is_open() -> None:
    done = _claim("done", status=VerificationStatus.SUPPORTED)
    assert dispatch(_state(done)) == ASSESS_NODE
    assert dispatch(_state()) == ASSESS_NODE


def test_dispatch_goes_to_assess_when_the_budget_is_used_up() -> None:
    state = _state(_claim("a"), spent=Usage(calls=100))
    assert dispatch(state) == ASSESS_NODE


def test_graph_runs_every_worker_sent_to_for_a_text_claim() -> None:
    ran: list[str] = []

    def worker(name: str):
        def node(payload: Any) -> dict[str, Any]:
            ran.append(name)
            return {}

        return node

    graph = StateGraph(InvestigationState)  # ty: ignore[invalid-argument-type]
    graph.add_node("plan", plan_node)
    graph.add_node("scout", worker("scout"))
    graph.add_node("reader", worker("reader"))
    graph.add_node(ASSESS_NODE, lambda state: {})
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", dispatch, ["scout", "reader", ASSESS_NODE])
    for name in ("scout", "reader"):
        graph.add_edge(name, ASSESS_NODE)
    graph.add_edge(ASSESS_NODE, END)

    result = graph.compile().invoke(_state(_claim("text only")))

    assert sorted(ran) == ["reader", "scout"]
    assert result["iteration"] == 1
    assert [e.stage for e in result["trace"]] == [Stage.PLAN]


def test_scout_share_counts_one_unit_per_route() -> None:
    # Two routes make the Scout two units of work: it gets twice the visual share,
    # so each route gets the same share as when it was its own node (100 calls / 3).
    route = dispatch_for(frozenset({SCOUT_NODE, VISUAL_NODE}), weights={SCOUT_NODE: 2})
    sends = route(_state(_claim("text")))

    assert isinstance(sends, list)
    calls = {s.node: s.arg["budget"].limits.max_calls for s in sends}
    assert calls == {"scout": 66, "reader": 33}


def test_dispatch_marks_a_search_for_an_insufficient_claim_as_a_gap() -> None:
    gap = _claim("gap", status=VerificationStatus.INSUFFICIENT)
    open_claim = _claim("open")
    sends = dispatch(_state(gap, open_claim))

    assert isinstance(sends, list)
    reasons = {s.arg["claim"].text: s.arg["reason"] for s in sends}
    assert reasons == {"gap": SearchReason.GAP, "open": SearchReason.INITIAL}
