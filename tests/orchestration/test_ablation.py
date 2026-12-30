import json
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from pydantic import BaseModel

from substantiate.agents.interfaces import WorkerRun, WorkerTask
from substantiate.agents.scout import Scout
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.enums import (
    Modality,
    SourceType,
    VerificationMethod,
    VerificationStatus,
)
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.domain.investigation import EvidenceBundle, Stage
from substantiate.llm.types import LLMResult
from substantiate.orchestration import ablation as ab
from substantiate.orchestration.graph import build_graph
from substantiate.orchestration.run import run_investigation
from substantiate.orchestration.state import SourceFacts

TODAY = date(2026, 12, 1)
QUERY = "does tool X support JSON output"
LIMITS = Limits(
    max_tokens=1_000_000,
    max_cost_usd=Decimal("10"),
    max_calls=500,
    max_seconds=1000.0,
)
REPLIES = {
    "QueryInterpretation": {"query_type": "verification", "rationale": "capability"},
    "Decomposition": {
        "questions": [
            {"question": "Tool X supports JSON output.", "claim_type": "capability"}
        ]
    },
    "RelationshipVerdict": {
        "relationship_type": "supports",
        "explanation": "quoted part",
    },
    "AdvisoryCheck": {"answers_query": True, "reason": "answers the query"},
    "DraftBody": {"sentences": [{"text": "Drafted.", "claim_labels": ["C1"]}]},
    "CandidateSet": {"candidates": [{"text": "Drafted.", "passage_labels": ["P1"]}]},
}


class FakeClient:
    """LLMClient stand-in: answers by schema name and records which schemas ran."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def generate[T: BaseModel](
        self,
        *,
        prompt: str,
        schema: type[T],
        tier,
        budget: Budget,
        images=(),
        allowed_providers=None,
    ) -> LLMResult[T]:
        self.calls.append(schema.__name__)
        output = schema.model_validate_json(json.dumps(REPLIES[schema.__name__]))
        charged = budget.charge(Usage(calls=1, cost_usd=Decimal("0.001")))
        return LLMResult(
            output=output, model="fake/model", usage=Usage(calls=1), budget=charged
        )


class CountingWorker:
    def __init__(self, name: str, evidence_ids: tuple[UUID, ...]) -> None:
        self.name = name
        self.calls = 0
        self._ids = evidence_ids

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        self.calls += 1
        charged = budget.charge(Usage(calls=1, cost_usd=Decimal("0.01")))
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=self.name,
            evidence_ids=self._ids,
            rationale="search",
        )
        return WorkerRun(bundle=bundle, budget=charged)


def _item(passage: str, origin: str) -> tuple[Evidence, SourceFacts]:
    item = Evidence(
        id=uuid4(),
        source_id=uuid4(),
        content=passage,
        modality=Modality.TEXT,
        extraction_method="test",
        content_hash=content_hash(passage),
    )
    facts = SourceFacts(
        origin=origin,
        source_type=SourceType.PEER_REVIEWED_PAPER,
        modality=Modality.TEXT,
        published_on=date(2026, 6, 1),
    )
    return item, facts


def _loader(*items: tuple[Evidence, SourceFacts]):
    table = {item.id: (item, facts) for item, facts in items}

    def load(ids):
        return {eid: table[eid] for eid in ids if eid in table}

    return load


@pytest.fixture
def two_sources():
    first, first_facts = _item("Tool X returns JSON.", "doi:10.1000/paper")
    second, second_facts = _item("Tool X docs list JSON.", "doi:10.1000/docs")
    workers = {
        "scout": Scout(
            {
                "web": CountingWorker("web", (first.id,)),
                "scholarly": CountingWorker("scholarly", (second.id,)),
            }
        ),
        "reader": CountingWorker("multimodal", ()),
    }
    load = _loader((first, first_facts), (second, second_facts))
    return workers, load


def run(config: ab.Ablation, workers, load, client: FakeClient, **extra):
    graph = build_graph(
        client=client,
        workers=workers,
        load=load,
        today=lambda: TODAY,
        ablation=config,
        **extra,
    )
    return graph, run_investigation(
        QUERY, limits=LIMITS, iteration_limit=3, graph=graph
    )


def test_low_cost_run_never_calls_the_vision_worker(two_sources) -> None:
    workers, load = two_sources

    run(ab.LOW_COST, workers, load, FakeClient())

    assert workers["reader"].calls == 0
    assert workers["scout"].route("web").calls > 0


@pytest.mark.parametrize("config", ab.CONFIGURATIONS, ids=lambda c: c.name)
def test_every_configuration_runs_and_terminates(config, two_sources) -> None:
    workers, load = two_sources

    _, result = run(config, workers, load, FakeClient())

    assert result.answer
    assert result.trace


def test_full_system_uses_every_worker_and_the_verifier(two_sources) -> None:
    workers, load = two_sources
    client = FakeClient()

    _, result = run(ab.FULL, workers, load, client)

    assert (
        workers["scout"].route("web").calls
        and workers["scout"].route("scholarly").calls
    )
    assert "RelationshipVerdict" in client.calls
    assert {r.verification_method for r in result.relationships} == {
        VerificationMethod.MODEL
    }


def test_without_web_no_web_worker_runs_and_no_web_nodes_are_wired(
    two_sources,
) -> None:
    workers, load = two_sources
    config = next(c for c in ab.CONFIGURATIONS if c.name == "no-web")

    graph, _ = run(config, workers, load, FakeClient(), investigate_contradictions=True)

    assert workers["scout"].route("web").calls == 0
    assert workers["scout"].route("scholarly").calls > 0
    nodes = set(graph.get_graph().nodes)
    assert {"web", "refresh", "investigate"}.isdisjoint(nodes)


def test_without_scholarly_only_web_searches(two_sources) -> None:
    workers, load = two_sources
    config = next(c for c in ab.CONFIGURATIONS if c.name == "no-scholarly")

    run(config, workers, load, FakeClient())

    assert workers["scout"].route("scholarly").calls == 0
    assert workers["scout"].route("web").calls > 0


def test_without_multimodal_the_visual_worker_is_not_in_the_graph(two_sources) -> None:
    workers, load = two_sources
    config = next(c for c in ab.CONFIGURATIONS if c.name == "no-multimodal")

    graph, _ = run(config, workers, load, FakeClient())

    assert "reader" not in graph.get_graph().nodes


def test_without_verifier_no_model_verdict_is_requested(two_sources) -> None:
    workers, load = two_sources
    client = FakeClient()
    config = next(c for c in ab.CONFIGURATIONS if c.name == "no-verifier")

    _, result = run(config, workers, load, client)

    assert "RelationshipVerdict" not in client.calls
    assert result.relationships
    assert {r.verification_method for r in result.relationships} == {
        VerificationMethod.RULE
    }
    assert {r.verification_status for r in result.relationships} == {
        VerificationStatus.SUPPORTED
    }


def test_without_sufficiency_there_is_one_round_then_the_answer(two_sources) -> None:
    workers, load = two_sources
    config = next(c for c in ab.CONFIGURATIONS if c.name == "no-sufficiency")

    graph, result = run(config, workers, load, FakeClient())

    rounds = [e for e in result.trace if e.stage is Stage.PLAN]
    assert len(rounds) == 1
    assert {"refresh", "investigate"}.isdisjoint(graph.get_graph().nodes)


def test_without_contradiction_node_investigate_is_not_wired(two_sources) -> None:
    workers, load = two_sources
    config = next(c for c in ab.CONFIGURATIONS if c.name == "no-contradiction")

    graph, _ = run(config, workers, load, FakeClient(), investigate_contradictions=True)
    full_graph = build_graph(
        client=FakeClient(),
        workers=workers,
        load=load,
        today=lambda: TODAY,
        investigate_contradictions=True,
    )

    assert "investigate" not in graph.get_graph().nodes
    assert "investigate" in full_graph.get_graph().nodes


def test_without_scout_no_text_route_runs_and_the_visual_reader_does(
    two_sources,
) -> None:
    workers, load = two_sources
    config = next(c for c in ab.CONFIGURATIONS if c.name == "no-scout")

    graph, _ = run(config, workers, load, FakeClient())

    assert workers["scout"].route("web").calls == 0
    assert workers["scout"].route("scholarly").calls == 0
    nodes = set(graph.get_graph().nodes)
    assert "scout" not in nodes
    assert "reader" in nodes


def test_ablation_names_are_unique_and_lookup_works() -> None:
    names = [c.name for c in ab.CONFIGURATIONS]

    assert len(names) == len(set(names)) == 8
    assert ab.by_name("no-verifier").verifier is False
    with pytest.raises(KeyError):
        ab.by_name("no-such-thing")


def test_ablation_refuses_unknown_or_empty_worker_sets() -> None:
    with pytest.raises(ValueError, match="unknown workers"):
        ab.Ablation("bad", workers=frozenset({"nope"}))
    with pytest.raises(ValueError, match="at least one worker"):
        ab.Ablation("empty", workers=frozenset())
