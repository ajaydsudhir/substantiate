from decimal import Decimal
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import pytest
from langgraph.graph import END, START, StateGraph

from substantiate.agents.interfaces import Finding, WorkerRun, WorkerTask
from substantiate.agents.scout import Scout
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.enums import (
    Modality,
    RelationshipType,
    SourceTier,
    SourceType,
    VerificationMethod,
    VerificationStatus,
)
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.domain.investigation import EvidenceBundle, Stage
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import LLMError, Tier
from substantiate.orchestration.dispatch import ASSESS_NODE, dispatch, plan_node
from substantiate.orchestration.state import (
    InvestigationState,
    SourceFacts,
    initial_state,
)
from substantiate.orchestration.work import (
    MAX_PAIRS_PER_CLAIM,
    verify_node,
    worker_node,
)
from substantiate.verification.acceptance import Judged, claim_status

CHEAP = ("openai/gpt-6-luna",)
QUERY = "does tool X support JSON output"


def _limits(calls: int = 100) -> Limits:
    return Limits(
        max_tokens=1_000_000,
        max_cost_usd=Decimal("10"),
        max_calls=calls,
        max_seconds=1000.0,
    )


def _evidence(label: str, modality: Modality = Modality.TEXT) -> Evidence:
    text = f"passage {label}"
    return Evidence(
        id=uuid5(NAMESPACE_URL, f"work/{label}"),
        source_id=uuid5(NAMESPACE_URL, f"work/src/{label}"),
        content=text,
        modality=modality,
        extraction_method="test",
        content_hash=content_hash(text),
    )


class Store:
    """Evidence by id, with the facts of its source (origin of its work)."""

    def __init__(
        self, items: dict[str, str], modality: Modality = Modality.TEXT
    ) -> None:
        self.by_id: dict[UUID, tuple[Evidence, SourceFacts]] = {}
        for label, origin in items.items():
            evidence = _evidence(label, modality)
            facts = SourceFacts(
                origin=origin,
                source_type=SourceType.PREPRINT,
                modality=modality,
                published_on=None,
            )
            self.by_id[evidence.id] = (evidence, facts)

    def __call__(self, ids):
        return {i: self.by_id[i] for i in ids if i in self.by_id}

    def id(self, label: str) -> UUID:
        return _evidence(label).id


class FakeWorker:
    def __init__(self, name: str, evidence_ids: tuple[UUID, ...], *, fail=False):
        self.name = name
        self._ids = evidence_ids
        self._fail = fail

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        if self._fail:
            raise RuntimeError("boom with a url https://secret.example/?key=1")
        budget = budget.charge(Usage(calls=1))
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=self.name,
            evidence_ids=self._ids,
            rationale="r",
        )
        findings = (
            (Finding(evidence_id=self._ids[0], reading="x"),) if self._ids else ()
        )
        return WorkerRun(bundle=bundle, budget=budget, findings=findings)


def _claim(text: str = QUERY) -> Claim:
    return Claim(
        id=uuid4(),
        investigation_id=uuid4(),
        text=text,
        claim_type="capability",
    )


def _state(
    claims: list[Claim], *, retrieved=(), stored=(), calls: int = 100
) -> InvestigationState:
    state = initial_state(
        investigation_id=claims[0].investigation_id if claims else uuid4(),
        session_id=uuid4(),
        query=QUERY,
        limits=_limits(calls),
        iteration_limit=3,
    )
    state["claims"] = claims
    state["retrieved"] = list(retrieved)
    state["stored"] = list(stored)
    return state


def _add_node(graph: Any, name: str, node: Any) -> None:
    # Worker nodes take a Send payload and verify takes a typed state; ty rejects both
    # against a TypedDict graph (see spikes/langgraph_worker.py). Runtime is fine.
    graph.add_node(name, node)


def _verdict(kind: str) -> str:
    return f'{{"relationship_type": "{kind}", "explanation": "quoted part"}}'


def _client(replies: list[str]) -> tuple[StructuredClient, ScriptedCompleter]:
    completer = ScriptedCompleter(replies)
    return StructuredClient(completer=completer, models={Tier.CHEAP: CHEAP}), completer


def _payload(claim: Claim, share_calls: int = 10) -> dict[str, Any]:
    return {
        "investigation_id": claim.investigation_id,
        "claim": claim,
        "budget": Budget(limits=_limits(share_calls)),
    }


# --- worker node -----------------------------------------------------------


def test_worker_node_returns_bundle_retrieved_pairs_and_spend() -> None:
    claim = _claim()
    ids = (uuid4(), uuid4())
    update = worker_node(FakeWorker("web", ids))(_payload(claim))

    assert update["bundles"][0].evidence_ids == ids
    assert update["retrieved"] == [(claim.id, ids[0]), (claim.id, ids[1])]
    assert update["spent"].calls == 1
    assert len(update["findings"]) == 1


def test_failing_worker_becomes_a_gap_without_the_error_text() -> None:
    claim = _claim()
    update = worker_node(FakeWorker("web", (), fail=True))(_payload(claim))

    assert update["gaps"] == [f"web failed for claim {claim.id}"]
    assert update["spent"] == Usage()  # a non-gateway failure spent nothing
    assert "secret" not in str(update)


# --- claim status ----------------------------------------------------------


def _rel(kind: RelationshipType) -> EvidenceRelationship:
    from substantiate.verification.relationship import status_for

    return EvidenceRelationship(
        claim_id=uuid4(),
        evidence_id=uuid4(),
        relationship_type=kind,
        explanation="e",
        verification_method=VerificationMethod.MODEL,
        verification_status=status_for(kind),
        verifier_model="m",
        prompt_version="p",
    )


@pytest.mark.parametrize(
    ("verdicts", "expected"),
    [
        ([], VerificationStatus.PENDING),
        ([(RelationshipType.SUPPORTS, "a")], VerificationStatus.SUPPORTED),
        (
            [(RelationshipType.PARTIALLY_SUPPORTS, "a")],
            VerificationStatus.PARTIALLY_SUPPORTED,
        ),
        ([(RelationshipType.DOES_NOT_ADDRESS, "a")], VerificationStatus.INSUFFICIENT),
        (
            [(RelationshipType.SUPPORTS, "a"), (RelationshipType.CONTRADICTS, "b")],
            VerificationStatus.CONTRADICTED,
        ),
        # Same work on both sides is still a contested claim.
        (
            [(RelationshipType.SUPPORTS, "a"), (RelationshipType.CONTRADICTS, "a")],
            VerificationStatus.CONTRADICTED,
        ),
    ],
)
def test_claim_status_rules(verdicts, expected) -> None:
    rels = [Judged(_rel(kind), origin, SourceTier.PRIMARY) for kind, origin in verdicts]
    assert claim_status(rels) is expected


# --- verify node -----------------------------------------------------------


def test_verify_checks_each_pair_once_and_sets_the_status() -> None:
    claim = _claim()
    store = Store({"a": "origin-a"})
    pairs = [(claim.id, store.id("a"))]
    client, completer = _client([_verdict("supports"), _verdict("supports")])
    state = _state([claim], retrieved=pairs)

    update = verify_node(client, store)(state)
    assert update["claims"][0].verification_status is VerificationStatus.SUPPORTED
    assert len(update["relationships"]) == 1
    assert len(completer.calls) == 2  # cascade: claim-first and evidence-first

    # A second round with the same pair asks the model nothing more.
    state["relationships"] = update["relationships"]
    again = verify_node(client, store)(state)
    assert again["relationships"] == []
    assert len(completer.calls) == 2


def test_contradicting_independent_work_marks_the_claim_contradicted() -> None:
    claim = _claim()
    store = Store({"a": "origin-a", "b": "origin-b"})
    pairs = [(claim.id, store.id("a")), (claim.id, store.id("b"))]
    client, _ = _client(
        [
            _verdict("supports"),
            _verdict("supports"),
            _verdict("contradicts"),
            _verdict("contradicts"),
        ]
    )
    update = verify_node(client, store)(_state([claim], retrieved=pairs))
    assert update["claims"][0].verification_status is VerificationStatus.CONTRADICTED


def test_claim_number_missing_from_a_supporting_table_adds_a_gap_note() -> None:
    claim = _claim("Tool X scores 91 on the benchmark")
    store = Store({"a": "origin-a"}, modality=Modality.TABLE)
    client, _ = _client([_verdict("supports"), _verdict("supports")])

    update = verify_node(client, store)(
        _state([claim], retrieved=[(claim.id, store.id("a"))])
    )

    assert update["claims"][0].verification_status is VerificationStatus.SUPPORTED
    assert any("numbers not found in table: 91" in gap for gap in update["gaps"])


def test_claim_number_check_applies_only_to_table_evidence() -> None:
    claim = _claim("Tool X scores 91 on the benchmark")
    store = Store({"a": "origin-a"})  # text evidence
    client, _ = _client([_verdict("supports"), _verdict("supports")])

    update = verify_node(client, store)(
        _state([claim], retrieved=[(claim.id, store.id("a"))])
    )

    assert not any("not found in table" in gap for gap in update["gaps"])


def test_supporting_table_without_claim_numbers_adds_no_gap_note() -> None:
    claim = _claim("Tool X returns JSON")
    store = Store({"a": "origin-a"}, modality=Modality.TABLE)
    client, _ = _client([_verdict("supports"), _verdict("supports")])

    update = verify_node(client, store)(
        _state([claim], retrieved=[(claim.id, store.id("a"))])
    )

    assert update["gaps"] == []


def test_pair_whose_evidence_is_missing_is_a_gap_not_a_crash() -> None:
    claim = _claim()
    client, completer = _client([])
    update = verify_node(client, Store({}))(
        _state([claim], retrieved=[(claim.id, uuid4())])
    )
    assert completer.calls == []
    assert update["gaps"] and "not found" in update["gaps"][0]


def test_budget_exhaustion_stops_verification_and_keeps_pending_status() -> None:
    claim = _claim()
    store = Store({"a": "origin-a", "b": "origin-b"})
    pairs = [(claim.id, store.id("a")), (claim.id, store.id("b"))]
    client, _ = _client([_verdict("supports"), _verdict("supports")])
    # 1 call is left after the first pair's two cheap calls: the second pair stops.
    update = verify_node(client, store)(_state([claim], retrieved=pairs, calls=2))

    assert update["gaps"] == ["verification stopped: budget exhausted"]
    assert len(update["relationships"]) == 1


# --- graph: plan, dispatch, workers, verify --------------------------------


def test_round_runs_workers_then_verify_exactly_once() -> None:
    claim = _claim()
    store = Store({"a": "origin-a", "b": "origin-b", "c": "origin-c"})
    client, completer = _client([_verdict("supports")] * 6)
    calls: dict[str, int] = {"verify": 0}

    def counted_verify(state):
        calls["verify"] += 1
        return verify_node(client, store)(state)

    graph = StateGraph(InvestigationState)  # ty: ignore[invalid-argument-type]
    graph.add_node("plan", plan_node)
    _add_node(
        graph,
        "scout",
        worker_node(
            Scout(
                {
                    "web": FakeWorker("web", (store.id("a"),)),
                    "scholarly": FakeWorker(
                        "scholarly", (store.id("b"), store.id("c"))
                    ),
                }
            )
        ),
    )
    _add_node(graph, "reader", worker_node(FakeWorker("reader", ())))
    graph.add_node("verify", counted_verify)
    graph.add_node(ASSESS_NODE, lambda state: {})
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", dispatch, ["scout", "reader", ASSESS_NODE])
    for worker in ("scout", "reader"):
        graph.add_edge(worker, "verify")
    graph.add_edge("verify", ASSESS_NODE)
    graph.add_edge(ASSESS_NODE, END)

    result = graph.compile().invoke(_state([claim]))

    assert calls["verify"] == 1
    assert result["claims"][0].verification_status is VerificationStatus.SUPPORTED
    assert len(result["relationships"]) == 3
    # The Scout returns one merged bundle; multimodal adds one, so two bundles.
    assert len(result["bundles"]) == 2
    assert [e.stage for e in result["trace"]] == [Stage.PLAN, Stage.VERIFY]
    assert len(completer.calls) == 6


def test_one_failed_worker_does_not_stop_the_round() -> None:
    claim = _claim()
    store = Store({"a": "origin-a"})
    client, _ = _client([_verdict("supports"), _verdict("supports")])

    graph = StateGraph(InvestigationState)  # ty: ignore[invalid-argument-type]
    graph.add_node("plan", plan_node)
    _add_node(
        graph,
        "scout",
        worker_node(
            Scout(
                {
                    "web": FakeWorker("web", (), fail=True),
                    "scholarly": FakeWorker("scholarly", (store.id("a"),)),
                }
            )
        ),
    )
    _add_node(graph, "reader", worker_node(FakeWorker("reader", ())))
    _add_node(graph, "verify", verify_node(client, store))
    graph.add_node(ASSESS_NODE, lambda state: {})
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", dispatch, ["scout", "reader", ASSESS_NODE])
    for worker in ("scout", "reader"):
        graph.add_edge(worker, "verify")
    graph.add_edge("verify", ASSESS_NODE)
    graph.add_edge(ASSESS_NODE, END)

    result = graph.compile().invoke(_state([claim]))

    assert any("web failed" in gap for gap in result["gaps"])
    assert result["claims"][0].verification_status is VerificationStatus.SUPPORTED


class _SpendThenFail:
    """A worker whose model call was billed, then the worker failed."""

    name = "web"

    def run(self, task, *, budget):
        raise LLMError(
            "reply lost",
            budget=budget.spend(Usage(calls=1, cost_usd=Decimal("0.002"))),
        )


def test_money_spent_before_a_worker_failure_is_kept() -> None:
    # Regression: a failed worker returned only its gap, so its spending was lost.
    claim = _claim()
    update = worker_node(_SpendThenFail())(_payload(claim))

    assert update["spent"].cost_usd == Decimal("0.002")
    assert update["spent"].calls == 1


def test_verification_is_capped_per_claim_per_round() -> None:
    # 25 passages for one claim: only the first MAX_PAIRS_PER_CLAIM are checked.
    claim = _claim()
    labels = {f"p{i}": f"origin-{i}" for i in range(25)}
    store = Store(labels)
    pairs = [(claim.id, store.id(label)) for label in labels]
    client, completer = _client([_verdict("contradicts")] * 200)

    update = verify_node(client, store)(_state([claim], retrieved=pairs))

    assert len(update["relationships"]) == MAX_PAIRS_PER_CLAIM
    assert len(completer.calls) <= 2 * MAX_PAIRS_PER_CLAIM
    skipped = 25 - MAX_PAIRS_PER_CLAIM
    assert any(f"{skipped} passages" in gap for gap in update["gaps"])


def test_stored_passages_are_verified_before_live_ones_under_the_cap() -> None:
    claim = _claim()
    labels = {f"live{i}": f"origin-{i}" for i in range(12)}
    labels["stored"] = "wikipedia"
    store = Store(labels)
    # The stored passage comes last in retrieval order but must still be checked.
    pairs = [(claim.id, store.id(label)) for label in labels if label != "stored"]
    pairs.append((claim.id, store.id("stored")))
    client, _ = _client([_verdict("supports")] * 200)

    update = verify_node(client, store)(
        _state([claim], retrieved=pairs, stored=[store.id("stored")])
    )

    checked = {r.evidence_id for r in update["relationships"]}
    assert store.id("stored") in checked


def test_capped_round_reports_the_pairs_still_waiting_for_a_verdict() -> None:
    claim = _claim()
    labels = {f"p{i}": f"origin-{i}" for i in range(25)}
    store = Store(labels)
    pairs = [(claim.id, store.id(label)) for label in labels]
    client, _ = _client([_verdict("contradicts")] * 200)

    update = verify_node(client, store)(_state([claim], retrieved=pairs))

    assert update["unverified"] == 25 - MAX_PAIRS_PER_CLAIM


def test_capped_round_leaves_budget_for_later_steps() -> None:
    # The 87-pair round from the investigation trace used most of a 200-call limit.
    claim = _claim()
    labels = {f"p{i}": f"origin-{i}" for i in range(87)}
    store = Store(labels)
    pairs = [(claim.id, store.id(label)) for label in labels]
    client, completer = _client([_verdict("supports")] * 400)

    update = verify_node(client, store)(_state([claim], retrieved=pairs, calls=200))

    assert len(completer.calls) <= 2 * MAX_PAIRS_PER_CLAIM
    assert update["spent"].calls <= 2 * MAX_PAIRS_PER_CLAIM
