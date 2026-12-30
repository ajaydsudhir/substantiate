from datetime import date
from decimal import Decimal
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from substantiate.agents.interfaces import WorkerRun, WorkerTask
from substantiate.agents.scout import Scout
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.claims import Claim
from substantiate.domain.enums import Modality, SourceType, VerificationStatus
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.domain.investigation import EvidenceBundle
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import RawCompletion, Tier, TransientError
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

TODAY = date(2026, 12, 1)
CHEAP = ("openai/gpt-6-luna",)
QUERY = "does tool X support JSON output"


def _limits(calls: int = 50) -> Limits:
    return Limits(
        max_tokens=1_000_000,
        max_cost_usd=Decimal("10"),
        max_calls=calls,
        max_seconds=1000.0,
    )


def _state(claim: Claim, *, calls: int = 50) -> InvestigationState:
    state = initial_state(
        investigation_id=uuid4(),
        session_id=uuid4(),
        query=QUERY,
        limits=_limits(calls),
        iteration_limit=3,
    )
    state["claims"] = [claim]
    state["iteration"] = 1
    return state


def _claim() -> Claim:
    return Claim(
        id=uuid4(),
        investigation_id=uuid4(),
        text=QUERY,
        claim_type="capability",
    )


def _evidence(text: str) -> tuple[Evidence, SourceFacts]:
    item = Evidence(
        id=uuid5(NAMESPACE_URL, text),
        source_id=uuid5(NAMESPACE_URL, f"source/{text}"),
        content=text,
        modality=Modality.TEXT,
        extraction_method="test",
        content_hash=content_hash(text),
    )
    facts = SourceFacts(
        origin=f"doi:10.1000/{text.replace(' ', '-')}",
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


def _add_node(graph: Any, name: str, node: Any) -> None:
    # Worker and verify nodes take a Send payload or typed state; ty rejects that
    # against a TypedDict graph (see spikes/langgraph_worker.py). Runtime is fine.
    graph.add_node(name, node)


def _verdict(kind: str = "supports") -> str:
    return f'{{"relationship_type": "{kind}", "explanation": "quoted part"}}'


class FailingWhenPassage:
    """Provider stand-in: fails for prompts that contain the bad passage."""

    def __init__(self, bad: str) -> None:
        self._bad = bad

    def complete(
        self,
        *,
        model: str,
        prompt: str,
        schema: type[BaseModel],
        max_output_tokens: int,
        images: Any = (),
    ) -> RawCompletion:
        if self._bad in prompt:
            raise TransientError("provider timeout")
        usage = Usage(tokens=10, cost_usd=Decimal("0.001"), calls=1)
        return RawCompletion(text=_verdict(), usage=usage)


class PassWorker:
    def __init__(self, name: str, evidence: UUID) -> None:
        self.name = name
        self._evidence = evidence

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        budget = budget.charge(Usage(calls=1))
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=self.name,
            evidence_ids=(self._evidence,),
            rationale="r",
        )
        return WorkerRun(bundle=bundle, budget=budget)


class FailWorker:
    name = "web"

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        raise RuntimeError("search provider down at https://secret.example/?key=1")


def test_budget_used_up_by_workers_does_not_crash_verification() -> None:
    claim = _claim()
    item, facts = _evidence("passage the budget no longer covers")
    state = _state(claim)
    state["retrieved"] = [(claim.id, item.id)]
    state["spent"] = Usage(calls=50)  # the workers used every call
    client = StructuredClient(
        completer=ScriptedCompleter([]), models={Tier.CHEAP: CHEAP}, max_attempts=1
    )

    update = verify_node(client, _loader((item, facts)))(state)

    assert update["gaps"] == ["verification skipped: budget exhausted"]
    assert update["new_sources"] == 0
    assert "relationships" not in update
    assert update["claims"][0].verification_status is VerificationStatus.PENDING


def test_provider_failure_on_one_pair_keeps_the_other_verdict() -> None:
    claim = _claim()
    good, good_facts = _evidence("good passage about JSON mode")
    bad, bad_facts = _evidence("BAD passage that times out")
    state = _state(claim)
    state["retrieved"] = [(claim.id, bad.id), (claim.id, good.id)]
    client = StructuredClient(
        completer=FailingWhenPassage("BAD passage"),
        models={Tier.CHEAP: CHEAP, Tier.STRONG: ("openai/strong",)},
        max_attempts=1,
    )

    update = verify_node(client, _loader((good, good_facts), (bad, bad_facts)))(state)

    assert update["gaps"] == [f"no verdict for claim {claim.id}"]
    assert len(update["relationships"]) == 1
    assert update["relationships"][0].evidence_id == good.id
    assert update["claims"][0].verification_status is VerificationStatus.SUPPORTED


def test_failing_worker_does_not_end_the_round() -> None:
    claim = _claim()
    item, facts = _evidence("scholarly passage on JSON mode")

    graph = StateGraph(InvestigationState)  # ty: ignore[invalid-argument-type]
    _add_node(graph, "plan", plan_node)
    _add_node(
        graph,
        "scout",
        worker_node(
            Scout(
                {
                    "web": FailWorker(),
                    "scholarly": PassWorker("scholarly", item.id),
                }
            )
        ),
    )
    _add_node(
        graph,
        "verify",
        verify_node(
            StructuredClient(
                completer=ScriptedCompleter([_verdict(), _verdict()]),
                models={Tier.CHEAP: CHEAP},
                max_attempts=1,
            ),
            _loader((item, facts)),
        ),
    )
    _add_node(
        graph,
        ASSESS_NODE,
        assess_node(None, today=lambda: TODAY),
    )
    _add_node(graph, ANSWER_NODE, lambda state: {})
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", dispatch, ["scout", ASSESS_NODE])
    graph.add_edge("scout", "verify")
    graph.add_edge("verify", ASSESS_NODE)
    graph.add_conditional_edges(
        ASSESS_NODE, route_after_assess, [PLAN_NODE, ANSWER_NODE]
    )
    graph.add_edge(ANSWER_NODE, END)

    result = graph.compile().invoke(_state(claim))

    assert result["outcome"] == "sufficient"
    assert f"web failed for claim {claim.id}" in result["gaps"]
    assert "search provider down" not in str(result["gaps"])
    assert result["claims"][0].verification_status is VerificationStatus.SUPPORTED
