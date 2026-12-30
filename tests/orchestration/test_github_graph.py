from datetime import date
from decimal import Decimal

import httpx

from substantiate.agents.github_tools import GitHubReleaseAndDocsLookup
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
from substantiate.retrieval.providers.github import GitHubProvider
from substantiate.retrieval.providers.registry import ProviderEntry, ProviderRegistry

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
REPO = {
    "full_name": "acme/tool",
    "html_url": "https://github.com/acme/tool",
    "description": "A tool with JSON mode",
}
RELEASE = {
    "html_url": "https://github.com/acme/tool/releases/tag/v2.1",
    "tag_name": "v2.1",
    "published_at": "2026-03-01T10:00:00Z",
    "body": "Adds JSON mode.",
}
DOCS = [{"type": "file", "name": "guide.md", "path": "docs/guide.md"}]


class FakeGitHub:
    """Stands in for api.github.com: search, latest release and the docs folder."""

    def __init__(self) -> None:
        self.paths: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.paths.append(request.url.path)
        routes = {
            "/search/repositories": {"items": [REPO]},
            "/repos/acme/tool/releases/latest": RELEASE,
            "/repos/acme/tool/contents/docs": DOCS,
        }
        if request.url.path not in routes:
            return httpx.Response(404, json={})
        return httpx.Response(200, json=routes[request.url.path])

    def provider(self) -> GitHubProvider:
        client = httpx.Client(transport=httpx.MockTransport(self.handler))
        return GitHubProvider(
            client, limiter=IntervalLimiter(0, sleep=lambda seconds: None)
        )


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


def test_a_found_repository_has_its_release_and_docs_ingested_in_the_graph() -> None:
    github = FakeGitHub()
    provider = github.provider()
    ingest = RecordingIngest()
    scholarly = scholarly_worker(
        registry=ProviderRegistry([ProviderEntry(provider=provider)]),
        ingest=ingest,
        bounds=Bounds(max_steps=20, max_calls=20),
        lookups=(GitHubReleaseAndDocsLookup(provider),),
    )
    completer = ScriptedCompleter([INTERPRET, DECOMPOSE])
    client = StructuredClient(
        completer=completer, models={Tier.CHEAP: CHEAP}, max_attempts=1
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

    assert ingest.urls[:3] == [
        "https://github.com/acme/tool",
        "https://github.com/acme/tool/releases/tag/v2.1",
        "https://github.com/acme/tool/blob/HEAD/docs/guide.md",
    ]
    assert "/repos/acme/tool/releases/latest" in github.paths
