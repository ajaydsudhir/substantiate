"""One end-to-end fixture per answer status. Each runs the full graph with fake replies.

The suite checks that every AnswerStatus is produced by a real run, not only by the
status rule in isolation.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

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
RECENT = date(2026, 6, 1)
OLD = date(2024, 1, 1)
CHEAP = ("openai/gpt-6-luna",)
STRONG = ("openai/strong-model",)
QUERY = "does tool X support JSON output and ship a CLI"
INTERPRET = '{"query_type": "verification", "rationale": "checks capabilities"}'
ONE_CLAIM = (
    '{"questions": [{"question": "Tool X supports JSON output.", '
    '"claim_type": "capability"}]}'
)
CANDIDATE = (
    '{"candidates": [{"text": "Tool X returns JSON.", "passage_labels": ["P1"]}]}'
)
TWO_CLAIMS = (
    '{"questions": [{"question": "Tool X supports JSON output.", '
    '"claim_type": "capability"},'
    ' {"question": "Tool X is free.", "claim_type": "capability"}]}'
)
CONTRADICTS = '{"relationship_type": "contradicts", "explanation": "quoted part"}'
DOES_NOT = '{"relationship_type": "does_not_address", "explanation": "off topic"}'
SUPPORTS = '{"relationship_type": "supports", "explanation": "quoted part"}'
DRAFT = '{"sentences": [{"text": "Drafted answer.", "claim_labels": ["C1"]}]}'
ADVISORY_YES = '{"answers_query": true, "reason": "the claims answer the query"}'
DRAFT = '{"sentences": [{"text": "Drafted answer.", "claim_labels": ["C1"]}]}'
LIMITS = Limits(
    max_tokens=1_000_000,
    max_cost_usd=Decimal("10"),
    max_calls=500,
    max_seconds=1000.0,
)


@dataclass
class Item:
    evidence: Evidence
    facts: SourceFacts


def _item(
    passage: str,
    origin: str,
    *,
    source_type: SourceType = SourceType.PEER_REVIEWED_PAPER,
    published: date = RECENT,
) -> Item:
    evidence = Evidence(
        id=uuid4(),
        source_id=uuid4(),
        content=passage,
        modality=Modality.TEXT,
        extraction_method="fixture",
        content_hash=content_hash(passage),
    )
    facts = SourceFacts(
        origin=origin,
        source_type=source_type,
        modality=Modality.TEXT,
        published_on=published,
    )
    return Item(evidence, facts)


class FixtureWorker:
    def __init__(self, name: str, evidence_ids: tuple[UUID, ...]) -> None:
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


def _run(
    replies: list[str],
    items: list[Item],
    web: tuple[UUID, ...],
    scholarly: tuple[UUID, ...] = (),
) -> AnswerStatus:
    table = {item.evidence.id: (item.evidence, item.facts) for item in items}
    client = StructuredClient(
        completer=ScriptedCompleter([*replies, DRAFT]),
        models={Tier.CHEAP: CHEAP, Tier.STRONG: STRONG},
        max_attempts=1,
    )
    graph = build_graph(
        client=client,
        workers={
            "scout": Scout(
                {
                    "web": FixtureWorker("web", web),
                    "scholarly": FixtureWorker("scholarly", scholarly),
                }
            ),
            "multimodal": FixtureWorker("multimodal", ()),
        },
        load=lambda ids: {eid: table[eid] for eid in ids if eid in table},
        today=lambda: TODAY,
    )
    result = run_investigation(QUERY, limits=LIMITS, iteration_limit=3, graph=graph)
    return result.answer_status


def _strong() -> AnswerStatus:
    first = _item("Tool X returns JSON.", "doi:10.1000/paper")
    second = _item("Tool X manual lists JSON.", "doi:10.1000/docs")
    return _run(
        [
            INTERPRET,
            ONE_CLAIM,
            CANDIDATE,
            SUPPORTS,
            SUPPORTS,
            ADVISORY_YES,
            DRAFT,
        ],
        [first, second],
        web=(first.evidence.id,),
        scholarly=(second.evidence.id,),
    )


def _limited() -> AnswerStatus:
    only = _item("Tool X returns JSON.", "doi:10.1000/paper")
    return _run(
        [INTERPRET, ONE_CLAIM, CANDIDATE, SUPPORTS], [only], web=(only.evidence.id,)
    )


def _none() -> AnswerStatus:
    return _run([INTERPRET, ONE_CLAIM], [], web=())


def _contradictory() -> AnswerStatus:
    agree = _item("Tool X returns JSON.", "doi:10.1000/a")
    disagree = _item("Tool X has no JSON mode.", "doi:10.1000/b")
    return _run(
        [INTERPRET, ONE_CLAIM, CANDIDATE, SUPPORTS, CONTRADICTS],
        [agree, disagree],
        web=(agree.evidence.id, disagree.evidence.id),
    )


def _insufficient() -> AnswerStatus:
    # Two questions. The passage supports the first; the second is not settled by it.
    passage = _item("Tool X returns JSON.", "doi:10.1000/paper")
    return _run(
        [INTERPRET, TWO_CLAIMS, CANDIDATE, SUPPORTS, CANDIDATE, DOES_NOT],
        [passage],
        web=(passage.evidence.id,),
    )


def _unreliable() -> AnswerStatus:
    blog = _item(
        "Tool X returns JSON, says a blog.",
        "https://blog.example/tool-x",
        source_type=SourceType.BLOG_POST,
    )
    return _run(
        [INTERPRET, ONE_CLAIM, CANDIDATE, SUPPORTS], [blog], web=(blog.evidence.id,)
    )


def _outdated() -> AnswerStatus:
    stale = _item("Tool X returns JSON.", "doi:10.1000/old", published=OLD)
    return _run(
        [INTERPRET, ONE_CLAIM, CANDIDATE, SUPPORTS], [stale], web=(stale.evidence.id,)
    )


SCENARIOS: dict[AnswerStatus, Callable[[], AnswerStatus]] = {
    AnswerStatus.STRONG: _strong,
    AnswerStatus.LIMITED: _limited,
    AnswerStatus.NONE: _none,
    AnswerStatus.CONTRADICTORY: _contradictory,
    AnswerStatus.INSUFFICIENT: _insufficient,
    AnswerStatus.UNRELIABLE: _unreliable,
    AnswerStatus.OUTDATED: _outdated,
}


def test_each_scenario_produces_its_own_status() -> None:
    for expected, scenario in SCENARIOS.items():
        assert scenario() is expected, expected


def test_the_suite_covers_every_answer_status() -> None:
    assert set(SCENARIOS) == set(AnswerStatus)
