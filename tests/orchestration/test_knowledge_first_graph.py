from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

from substantiate.agents.interfaces import WorkerRun, WorkerTask
from substantiate.agents.knowledge_base import KnowledgeFirstWorker
from substantiate.agents.scout import Scout
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.enums import (
    AnswerStatus,
    Modality,
    SourceType,
    VerificationStatus,
)
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.domain.investigation import EvidenceBundle
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier
from substantiate.orchestration.graph import build_graph
from substantiate.orchestration.run import run_investigation
from substantiate.orchestration.state import SourceFacts
from substantiate.retrieval.interfaces import Hit

TODAY = date(2026, 12, 1)
CHEAP = ("openai/gpt-6-luna",)
QUERY = "does tool X support JSON output"
CLAIM = "Tool X supports JSON output."
PASSAGE = "Tool X returns JSON when asked."
INTERPRET = '{"query_type": "verification", "rationale": "checks a capability"}'
DECOMPOSE = (
    '{"questions": [{"question": "Tool X supports JSON output.", '
    '"claim_type": "capability"}]}'
)
CANDIDATE = (
    '{"candidates": [{"text": "Tool X supports JSON output.", '
    '"passage_labels": ["P1"]}]}'
)
SUPPORTS = '{"relationship_type": "supports", "explanation": "quoted part"}'
ADVISORY_YES = '{"answers_query": true, "reason": "the claim answers the query"}'
DRAFT = (
    '{"sentences": [{"text": "Tool X supports JSON output.", "claim_labels": ["C1"]}]}'
)
LIMITS = Limits(
    max_tokens=1_000_000,
    max_cost_usd=Decimal("10"),
    max_calls=500,
    max_seconds=1000.0,
)


class StoredRetriever:
    name = "fixed"

    def __init__(self, hits: list[Hit]) -> None:
        self._hits = hits

    def retrieve(self, query, filters, k):
        return self._hits[:k]


class YesJudge:
    def supports(self, claim, hit, budget):
        return True, budget.charge(Usage(calls=1))


class LiveWeb:
    name = "web"

    def __init__(self, evidence_id: UUID) -> None:
        self.calls = 0
        self._id = evidence_id

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        self.calls += 1
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=self.name,
            evidence_ids=(self._id,),
            rationale="live search",
        )
        return WorkerRun(bundle=bundle, budget=budget.charge(Usage(calls=1)))


class EmptyWorker:
    def __init__(self, name: str) -> None:
        self.name = name

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=self.name,
            evidence_ids=(),
            rationale="nothing",
        )
        return WorkerRun(bundle=bundle, budget=budget)


def _passage(text: str = PASSAGE, origin: str = "doi:10.1000/tool-x-paper"):
    item = Evidence(
        id=uuid4(),
        source_id=uuid4(),
        content=text,
        modality=Modality.TEXT,
        extraction_method="test",
        content_hash=content_hash(text),
    )
    facts = SourceFacts(
        origin=origin,
        source_type=SourceType.PEER_REVIEWED_PAPER,
        modality=Modality.TEXT,
        published_on=date(2026, 6, 1),
    )
    return item, facts


def _run(client, web, stored):
    table = {item.id: (item, facts) for item, facts in stored}
    graph = build_graph(
        client=client,
        workers={
            "scout": Scout({"web": web, "scholarly": EmptyWorker("scholarly")}),
            "multimodal": EmptyWorker("multimodal"),
        },
        load=lambda ids: {i: table[i] for i in ids if i in table},
        today=lambda: TODAY,
    )
    return run_investigation(QUERY, limits=LIMITS, iteration_limit=3, graph=graph)


def _client(replies: list[str]) -> tuple[StructuredClient, ScriptedCompleter]:
    completer = ScriptedCompleter(replies)
    client = StructuredClient(
        completer=completer,
        models={Tier.CHEAP: CHEAP, Tier.STRONG: CHEAP},
        max_attempts=1,
    )
    return client, completer


def test_two_stored_passages_answer_before_any_live_search() -> None:
    first = _passage()
    second = _passage("Tool X emits JSON on request.", "doi:10.1000/tool-x-docs")
    live = LiveWeb(evidence_id=uuid4())
    web = KnowledgeFirstWorker(
        retriever=StoredRetriever(
            [
                Hit(evidence_id=first[0].id, content=PASSAGE, score=0.9),
                Hit(evidence_id=second[0].id, content=second[0].content, score=0.8),
            ]
        ),
        judge=YesJudge(),
        live=live,
        need=2,
        k=2,
    )
    # interpret, decompose, two verdicts per passage (both orders), advisory check
    client, completer = _client(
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

    result = _run(client, web, [first, second])

    assert live.calls == 0  # the live search never ran
    assert len(completer.calls) == 7  # every scripted reply was used
    assert result.claims[0].verification_status is VerificationStatus.SUPPORTED
    assert result.answer_status is AnswerStatus.STRONG


def test_one_stored_passage_is_not_enough_and_the_live_search_runs() -> None:
    stored = _passage()
    live = LiveWeb(evidence_id=uuid4())
    web = KnowledgeFirstWorker(
        retriever=StoredRetriever(
            [Hit(evidence_id=stored[0].id, content=PASSAGE, score=0.9)]
        ),
        judge=YesJudge(),
        live=live,
        need=2,
        k=2,
    )
    # The stored candidate is pooled with the live results and verified by the model.
    client, _ = _client(
        [INTERPRET, DECOMPOSE, CANDIDATE, SUPPORTS, SUPPORTS, ADVISORY_YES, DRAFT]
    )

    _run(client, web, [stored])

    # One initial live search, then one refresh search: the verified stored passage
    # supports the claim with one source, short of the two required (step 232).
    assert live.calls == 2
