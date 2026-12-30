"""End to end: a run that runs out of budget stops and gives a qualified answer."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

from substantiate.agents.interfaces import WorkerRun, WorkerTask
from substantiate.agents.scout import Scout
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.enums import AnswerStatus, Modality, SourceType
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.domain.investigation import EvidenceBundle
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier
from substantiate.orchestration.graph import build_graph
from substantiate.orchestration.run import run_investigation
from substantiate.orchestration.state import SourceFacts

TODAY = date(2026, 12, 1)
CHEAP = ("openai/gpt-6-luna",)
STRONG = ("openai/strong-model",)
QUERY = "does tool X support JSON output"
INTERPRET = '{"query_type": "verification", "rationale": "checks a capability"}'
DECOMPOSE = (
    '{"questions": [{"question": "Tool X supports JSON output.", '
    '"claim_type": "capability"}]}'
)
SUPPORTS = '{"relationship_type": "supports", "explanation": "quoted part"}'


class FixtureWorker:
    def __init__(self, name: str, evidence_ids: tuple) -> None:
        self.name = name
        self._ids = evidence_ids

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        budget = budget.charge(Usage(calls=1, cost_usd=Decimal("0.01")))
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=self.name,
            evidence_ids=self._ids,
            rationale="search",
        )
        return WorkerRun(bundle=bundle, budget=budget)


def test_run_stops_at_the_call_limit_and_the_answer_says_so() -> None:
    passage = "Tool X returns JSON."
    evidence = Evidence(
        id=uuid4(),
        source_id=uuid4(),
        content=passage,
        modality=Modality.TEXT,
        extraction_method="fixture",
        content_hash=content_hash(passage),
    )
    facts = SourceFacts(
        origin="doi:10.1000/paper",
        source_type=SourceType.PEER_REVIEWED_PAPER,
        modality=Modality.TEXT,
        published_on=date(2026, 6, 1),
    )
    # interpret and decompose use two calls; the three workers share the rest (one
    # each), so verification has no calls left.
    limits = Limits(
        max_tokens=1_000_000,
        max_cost_usd=Decimal("10"),
        max_calls=5,
        max_seconds=1000.0,
    )
    completer = ScriptedCompleter([INTERPRET, DECOMPOSE, SUPPORTS, SUPPORTS])
    client = StructuredClient(
        completer=completer,
        models={Tier.CHEAP: CHEAP, Tier.STRONG: STRONG},
        max_attempts=1,
    )
    graph = build_graph(
        client=client,
        workers={
            "scout": Scout(
                {
                    "web": FixtureWorker("web", (evidence.id,)),
                    "scholarly": FixtureWorker("scholarly", ()),
                }
            ),
            "multimodal": FixtureWorker("multimodal", ()),
        },
        load=lambda ids: {evidence.id: (evidence, facts)} if evidence.id in ids else {},
        today=lambda: TODAY,
    )

    result = run_investigation(QUERY, limits=limits, iteration_limit=5, graph=graph)

    assert result.answer_status is not AnswerStatus.STRONG
    assert "investigation budget used up before the answer" in result.answer
    assert any("verification skipped: budget exhausted" in g for g in result.gaps)
    assert result.spent.calls <= limits.max_calls  # never crossed the cap
    assert len(completer.calls) < 4  # verification did not run to completion
