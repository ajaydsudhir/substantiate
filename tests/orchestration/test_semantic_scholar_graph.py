from datetime import date
from decimal import Decimal

import httpx

from substantiate.agents.interfaces import Bounds, WorkerRun, WorkerTask
from substantiate.agents.scholarly import scholarly_worker
from substantiate.agents.scout import Scout
from substantiate.agents.search_ingest import IngestOutcome
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.investigation import EvidenceBundle
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier
from substantiate.orchestration.graph import build_graph
from substantiate.orchestration.run import run_investigation
from substantiate.retrieval.providers.base import IntervalLimiter
from substantiate.retrieval.providers.registry import ProviderEntry, ProviderRegistry
from substantiate.retrieval.providers.semantic_scholar import (
    S2_URL,
    SemanticScholarProvider,
)

TODAY = date(2026, 12, 1)
CHEAP = ("openai/gpt-6-luna",)
QUERY = "does tool X support JSON output"
INTERPRET = '{"query_type": "capability_check", "rationale": "checks a capability"}'
DECOMPOSE = (
    '{"questions": [{"question": "Tool X supports JSON output.", '
    '"claim_type": "capability"}]}'
)
LIMITS = Limits(
    max_tokens=1_000_000,
    max_cost_usd=Decimal("10"),
    max_calls=500,
    max_seconds=1000.0,
)
PAPER = {
    "paperId": "abc",
    "title": "Structured output in language models",
    "url": "https://www.semanticscholar.org/paper/abc",
    "abstract": "We study JSON output.",
    "publicationDate": "2025-06-01",
    "externalIds": {"ArXiv": "2506.00001"},
    "publicationTypes": None,
}


class FakeSemanticScholar:
    """Stands in for api.semanticscholar.org: paper search only."""

    def __init__(self, status: int = 200) -> None:
        self.status = status
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status, json={})
        return httpx.Response(200, json={"total": 1, "data": [PAPER]})

    def provider(self) -> SemanticScholarProvider:
        client = httpx.Client(transport=httpx.MockTransport(self.handler))
        return SemanticScholarProvider(client, limiter=IntervalLimiter(0.0))


class RecordingIngest:
    def __init__(self) -> None:
        self.urls: list[str] = []

    def __call__(self, result, url, budget) -> IngestOutcome:
        self.urls.append(url)
        # Nothing is stored, so verification has no evidence and makes no calls.
        return IngestOutcome(evidence_ids=(), budget=budget.charge(Usage(calls=1)))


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


def _run(fake: FakeSemanticScholar, ingest: RecordingIngest) -> None:
    scholarly = scholarly_worker(
        registry=ProviderRegistry([ProviderEntry(provider=fake.provider())]),
        ingest=ingest,
        bounds=Bounds(max_steps=20, max_calls=20),
    )
    client = StructuredClient(
        completer=ScriptedCompleter([INTERPRET, DECOMPOSE]),
        models={Tier.CHEAP: CHEAP},
        max_attempts=1,
    )
    graph = build_graph(
        client=client,
        workers={
            "scout": Scout({"web": EmptyWorker("web"), "scholarly": scholarly}),
            "multimodal": EmptyWorker("multimodal"),
        },
        load=lambda ids: {},
        today=lambda: TODAY,
    )
    run_investigation(QUERY, limits=LIMITS, iteration_limit=1, graph=graph)


def test_a_semantic_scholar_paper_is_searched_and_ingested_in_the_graph() -> None:
    fake = FakeSemanticScholar()
    ingest = RecordingIngest()

    _run(fake, ingest)

    assert [str(request.url.copy_with(query=None)) for request in fake.requests] == [
        S2_URL
    ]
    assert ingest.urls == ["https://www.semanticscholar.org/paper/abc"]


def test_a_refused_semantic_scholar_call_is_a_gap_and_the_run_completes() -> None:
    fake = FakeSemanticScholar(status=429)
    ingest = RecordingIngest()

    _run(fake, ingest)

    assert len(fake.requests) == 1
    assert ingest.urls == []
