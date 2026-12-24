from datetime import date
from decimal import Decimal
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from langgraph.graph import END, START, StateGraph

from substantiate.agents.interfaces import WorkerRun, WorkerTask
from substantiate.domain.budget import Budget, Limits
from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.enums import (
    Modality,
    RelationshipType,
    SourceType,
    VerificationMethod,
    VerificationStatus,
)
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.domain.investigation import EvidenceBundle, Stage
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier
from substantiate.orchestration.assess import (
    ANSWER_NODE,
    PLAN_NODE,
    assess_node,
    route_after_assess,
)
from substantiate.orchestration.dispatch import ASSESS_NODE, dispatch, plan_node
from substantiate.orchestration.state import (
    InvestigationState,
    SourceFacts,
    initial_state,
)
from substantiate.orchestration.work import verify_node, worker_node
from substantiate.verification.relationship import status_for

TODAY = date(2026, 12, 1)
CHEAP = ("openai/gpt-6-luna",)
QUERY = "does tool X support JSON output"


def _limits() -> Limits:
    return Limits(
        max_tokens=1_000_000,
        max_cost_usd=Decimal("10"),
        max_calls=500,
        max_seconds=1000.0,
    )


def _state(
    claims: list[Claim],
    *,
    iteration: int = 1,
    limit: int = 3,
    new_sources: int = -1,
    relationships: list[EvidenceRelationship] | None = None,
    sources: dict[UUID, SourceFacts] | None = None,
    investigated: list[UUID] | None = None,
) -> InvestigationState:
    state = initial_state(
        investigation_id=uuid4(),
        session_id=uuid4(),
        query=QUERY,
        limits=_limits(),
        iteration_limit=limit,
    )
    state["claims"] = claims
    state["iteration"] = iteration
    state["new_sources"] = new_sources
    state["relationships"] = relationships or []
    state["sources"] = sources or {}
    state["investigated"] = investigated or []
    return state


def _claim(status: VerificationStatus = VerificationStatus.PENDING, **kw) -> Claim:
    return Claim(
        id=uuid4(),
        investigation_id=uuid4(),
        text=QUERY,
        claim_type="capability",
        verification_status=status,
        **kw,
    )


def _facts(published: date | None = date(2026, 6, 1)) -> SourceFacts:
    return SourceFacts(
        origin="doi:10.1000/primary",
        source_type=SourceType.PEER_REVIEWED_PAPER,
        modality=Modality.TEXT,
        published_on=published,
    )


def _supports(claim: Claim, evidence_id: UUID, verdict=RelationshipType.SUPPORTS):
    return EvidenceRelationship(
        claim_id=claim.id,
        evidence_id=evidence_id,
        relationship_type=verdict,
        explanation="quoted",
        verification_method=VerificationMethod.MODEL,
        verification_status=status_for(verdict),
        verifier_model="m",
        prompt_version="p",
    )


def _run(state: InvestigationState, client=None) -> dict[str, Any]:
    return assess_node(client, today=lambda: TODAY)(state)


def _add_node(graph: Any, name: str, node: Any) -> None:
    # Worker nodes take a Send payload; ty rejects that against a TypedDict graph
    # (see spikes/langgraph_worker.py). Runtime is fine.
    graph.add_node(name, node)


def _advisory(*replies: str):
    completer = ScriptedCompleter(list(replies))
    client = StructuredClient(
        completer=completer, models={Tier.CHEAP: CHEAP}, max_attempts=1
    )
    return client, completer


def test_supported_claim_with_a_credible_dated_source_is_sufficient() -> None:
    claim = _claim(VerificationStatus.SUPPORTED)
    evidence = uuid4()
    state = _state(
        [claim],
        relationships=[_supports(claim, evidence)],
        sources={evidence: _facts()},
        new_sources=1,
    )
    update = _run(state)

    assert update["outcome"] == "sufficient"
    assert update["open_gaps"] == []
    assert route_after_assess({**state, **update}) == ANSWER_NODE


def test_open_claim_with_new_sources_continues_the_loop() -> None:
    state = _state([_claim()], iteration=1, new_sources=2)
    update = _run(state)

    assert update["outcome"] == "continue"
    assert route_after_assess({**state, **update}) == PLAN_NODE


def test_no_new_sources_in_a_round_stalls_the_loop() -> None:
    state = _state(
        [_claim(VerificationStatus.INSUFFICIENT)], iteration=2, new_sources=0
    )
    update = _run(state)
    assert update["outcome"] == "stalled"
    assert route_after_assess({**state, **update}) == ANSWER_NODE


def test_iteration_limit_stops_the_loop_even_with_progress() -> None:
    state = _state([_claim()], iteration=3, limit=3, new_sources=5)
    assert _run(state)["outcome"] == "stalled"


def test_undated_evidence_is_a_gap_that_keeps_the_loop_going() -> None:
    claim = _claim(VerificationStatus.SUPPORTED)
    evidence = uuid4()
    state = _state(
        [claim],
        relationships=[_supports(claim, evidence)],
        sources={evidence: _facts(published=None)},
        new_sources=1,
    )
    update = _run(state)
    assert update["outcome"] == "continue"
    assert any("evidence date unknown" in gap for gap in update["open_gaps"])


def test_contradiction_blocks_sufficiency_until_it_is_investigated() -> None:
    claim = _claim(VerificationStatus.CONTRADICTED)
    evidence = uuid4()
    relationships = [_supports(claim, evidence)]
    sources = {evidence: _facts()}

    blocked = _run(
        _state([claim], relationships=relationships, sources=sources, new_sources=1)
    )
    assert blocked["outcome"] != "sufficient"

    attempted = _run(
        _state(
            [claim],
            relationships=relationships,
            sources=sources,
            new_sources=1,
            investigated=[claim.id],
        )
    )
    assert attempted["outcome"] == "sufficient"


def test_advisory_no_blocks_a_sufficient_round() -> None:
    claim = _claim(VerificationStatus.SUPPORTED)
    evidence = uuid4()
    state = _state(
        [claim],
        relationships=[_supports(claim, evidence)],
        sources={evidence: _facts()},
        new_sources=1,
    )
    client, completer = _advisory(
        '{"answers_query": false, "reason": "misses the second part"}'
    )
    update = _run(state, client)

    assert len(completer.calls) == 1
    assert update["outcome"] == "continue"
    assert (
        "draft: advisory check says it does not answer the query" in update["open_gaps"]
    )


def test_advisory_yes_does_not_allow_stopping_on_its_own() -> None:
    # The rule says continue (claim still pending), so the advisory is never asked.
    client, completer = _advisory('{"answers_query": true, "reason": "yes"}')
    update = _run(_state([_claim()], new_sources=1), client)

    assert completer.calls == []
    assert update["outcome"] == "continue"


def test_advisory_that_fails_does_not_block() -> None:
    claim = _claim(VerificationStatus.SUPPORTED)
    evidence = uuid4()
    state = _state(
        [claim],
        relationships=[_supports(claim, evidence)],
        sources={evidence: _facts()},
        new_sources=1,
    )
    client, completer = _advisory("not json")
    update = _run(state, client)

    assert len(completer.calls) == 1
    assert update["outcome"] == "sufficient"


def test_advisory_that_would_cross_the_budget_is_skipped_not_fatal() -> None:
    # Regression: the pre-call check raised BudgetExceeded, which the advisory did not
    # catch, so the run failed instead of stopping with the sufficient answer.
    claim = _claim(VerificationStatus.SUPPORTED)
    evidence = uuid4()
    state = _state(
        [claim],
        relationships=[_supports(claim, evidence)],
        sources={evidence: _facts()},
        new_sources=1,
    )
    state["limits"] = Limits(
        max_tokens=50, max_cost_usd=Decimal("10"), max_calls=500, max_seconds=1000.0
    )
    client, completer = _advisory('{"answers_query": false, "reason": "no"}')
    update = _run(state, client)

    assert completer.calls == []
    assert update["outcome"] == "sufficient"


def test_assess_writes_a_trace_event_and_the_advisory_spend() -> None:
    claim = _claim(VerificationStatus.SUPPORTED)
    evidence = uuid4()
    state = _state(
        [claim],
        relationships=[_supports(claim, evidence)],
        sources={evidence: _facts()},
        new_sources=1,
    )
    client, _ = _advisory('{"answers_query": true, "reason": "yes"}')
    update = _run(state, client)

    assert update["spent"].calls == 1
    (event,) = update["trace"]
    assert event.stage is Stage.ASSESS
    assert event.decision == {"outcome": "sufficient", "gaps": 0}


def test_loop_terminates_when_no_progress_is_made() -> None:
    claim = _claim()
    evidence = uuid5(NAMESPACE_URL, "loop/evidence")

    class Web:
        name = "web"

        def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
            bundle = EvidenceBundle(
                investigation_id=task.investigation_id,
                worker=self.name,
                evidence_ids=(evidence,),
                rationale="r",
            )
            return WorkerRun(bundle=bundle, budget=budget)

    def facts_loader(ids):
        text = "passage about tool X"
        item = Evidence(
            id=evidence,
            source_id=uuid5(NAMESPACE_URL, "loop/source"),
            content=text,
            modality=Modality.TEXT,
            extraction_method="test",
            content_hash=content_hash(text),
        )
        return {evidence: (item, _facts(published=TODAY))} if evidence in ids else {}

    # Every verdict says the evidence does not address the claim: insufficient.
    verdict = '{"relationship_type": "does_not_address", "explanation": "off topic"}'
    client = StructuredClient(
        completer=ScriptedCompleter([verdict] * 10),
        models={Tier.CHEAP: CHEAP},
        max_attempts=1,
    )
    graph = StateGraph(InvestigationState)  # ty: ignore[invalid-argument-type]
    graph.add_node("plan", plan_node)
    _add_node(graph, "web", worker_node(Web()))
    _add_node(graph, "scholarly", worker_node(Web()))
    _add_node(graph, "verify", verify_node(client, facts_loader))
    _add_node(graph, ASSESS_NODE, assess_node(None, today=lambda: TODAY))
    _add_node(graph, ANSWER_NODE, lambda state: {})
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", dispatch, ["web", "scholarly", ASSESS_NODE])
    graph.add_edge("web", "verify")
    graph.add_edge("scholarly", "verify")
    graph.add_edge("verify", ASSESS_NODE)
    graph.add_conditional_edges(
        ASSESS_NODE, route_after_assess, [PLAN_NODE, ANSWER_NODE]
    )
    graph.add_edge(ANSWER_NODE, END)

    state = _state([claim], iteration=0, limit=5)
    result = graph.compile().invoke(state, {"recursion_limit": 40})

    assert result["outcome"] == "stalled"
    assert result["iteration"] == 2  # round 2 found nothing new, so it stopped
    assert result["claims"][0].verification_status is VerificationStatus.INSUFFICIENT
