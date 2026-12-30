from datetime import date
from decimal import Decimal
from uuid import uuid4

from substantiate.agents.interfaces import WorkerRun, WorkerTask
from substantiate.agents.scout import Scout
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.domain.investigation import EvidenceBundle
from substantiate.evaluation.agent_b5 import orchestrator_variant
from substantiate.evaluation.dataset import Question
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier
from substantiate.orchestration.state import SourceFacts

TODAY = date(2026, 12, 1)
CHEAP = ("openai/gpt-6-luna",)
STRONG = ("openai/strong-model",)
QUESTION = Question(id="q1", dataset="fixture", text="does tool X support JSON output")
INTERPRET = '{"query_type": "verification", "rationale": "checks a capability"}'
DECOMPOSE = (
    '{"questions": [{"question": "Tool X supports JSON output.", '
    '"claim_type": "capability"}]}'
)
CANDIDATE = '{"candidates": [{"text": "Drafted answer.", "passage_labels": ["P1"]}]}'
SUPPORTS = '{"relationship_type": "supports", "explanation": "quoted part"}'
ADVISORY_YES = '{"answers_query": true, "reason": "the claim answers the query"}'
DRAFT = '{"sentences": [{"text": "Drafted answer.", "claim_labels": ["C1"]}]}'
LIMITS = Limits(
    max_tokens=1_000_000,
    max_cost_usd=Decimal("10"),
    max_calls=500,
    max_seconds=1000.0,
)


def _item(passage: str, origin: str) -> tuple[Evidence, SourceFacts]:
    item = Evidence(
        id=uuid4(),
        source_id=uuid4(),
        content=passage,
        modality=Modality.TEXT,
        extraction_method="fixture",
        content_hash=content_hash(passage),
    )
    facts = SourceFacts(
        origin=origin,
        source_type=SourceType.PEER_REVIEWED_PAPER,
        modality=Modality.TEXT,
        published_on=date(2026, 6, 1),
    )
    return item, facts


class FixtureWorker:
    def __init__(self, name: str, evidence_ids: tuple) -> None:
        self.name = name
        self._ids = evidence_ids
        self.calls = 0

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        self.calls += 1
        budget = budget.charge(Usage(calls=1, cost_usd=Decimal("0.01")))
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=self.name,
            evidence_ids=self._ids,
            rationale="search",
        )
        return WorkerRun(bundle=bundle, budget=budget)


def test_b5_uses_separate_workers_and_answers_the_fixture() -> None:
    first, first_facts = _item("Tool X returns JSON.", "doi:10.1000/paper")
    second, second_facts = _item("Tool X manual lists JSON.", "doi:10.1000/docs")
    table = {first.id: (first, first_facts), second.id: (second, second_facts)}
    completer = ScriptedCompleter(
        [
            INTERPRET,
            DECOMPOSE,
            CANDIDATE,
            SUPPORTS,
            SUPPORTS,
            ADVISORY_YES,
            DRAFT,
        ]
    )
    client = StructuredClient(
        completer=completer,
        models={Tier.CHEAP: CHEAP, Tier.STRONG: STRONG},
        max_attempts=1,
    )
    web = FixtureWorker("web", (first.id,))
    variant = orchestrator_variant(
        client=client,
        workers={
            "scout": Scout(
                {"web": web, "scholarly": FixtureWorker("scholarly", (second.id,))}
            ),
            "multimodal": FixtureWorker("multimodal", ()),
        },
        load=lambda ids: {eid: table[eid] for eid in ids if eid in table},
        today=lambda: TODAY,
    )

    result = variant.answer(QUESTION, budget=Budget(limits=LIMITS))

    assert variant.name == "B5"
    assert result.text.startswith("Verified:")
    assert len(completer.calls) == 7
    assert web.calls == 1  # one round of search; no contradiction investigation
