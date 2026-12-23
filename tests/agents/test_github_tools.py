from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import httpx
import pytest

from substantiate.agents.github_tools import GitHubReleaseAndDocsLookup
from substantiate.agents.interfaces import Bounds, WorkerTask
from substantiate.agents.scholarly import scholarly_worker
from substantiate.agents.search_ingest import IngestOutcome
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter
from substantiate.retrieval.providers.fake import FakeSearchProvider
from substantiate.retrieval.providers.github import GitHubProvider
from substantiate.retrieval.providers.registry import ProviderEntry, ProviderRegistry

REPO = "https://github.com/acme/tool"
QUERY = "tool X release notes"


def _budget() -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=10_000,
            max_cost_usd=Decimal("10"),
            max_calls=100,
            max_seconds=1000.0,
        )
    )


def _repo(url: str = REPO) -> SearchResult:
    return SearchResult(
        provider="github",
        title="acme/tool",
        url=url,
        origin=url,
        source_type=SourceType.CODE_REPOSITORY,
        published_on=None,
        snippet="",
    )


def _github(routes: dict[str, tuple[int, object]]) -> GitHubProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        status, body = routes.get(request.url.path, (404, {}))
        return httpx.Response(status, json=body)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return GitHubProvider(
        client, limiter=IntervalLimiter(0, sleep=lambda seconds: None)
    )


RELEASE = {
    "html_url": "https://github.com/acme/tool/releases/tag/v2.1",
    "tag_name": "v2.1",
    "published_at": "2026-03-01T10:00:00Z",
    "body": "Adds JSON mode.",
}
DOCS = [
    {"type": "file", "name": "guide.md", "path": "docs/guide.md"},
    {"type": "file", "name": "api notes.rst", "path": "docs/api notes.rst"},
    {"type": "file", "name": "logo.png", "path": "docs/logo.png"},
]


def test_release_and_doc_urls_are_returned_in_that_order() -> None:
    provider = _github(
        {
            "/repos/acme/tool/releases/latest": (200, RELEASE),
            "/repos/acme/tool/contents/docs": (200, DOCS),
        }
    )
    lookup = GitHubReleaseAndDocsLookup(provider)

    assert lookup.urls(_repo()) == [
        "https://github.com/acme/tool/releases/tag/v2.1",
        "https://github.com/acme/tool/blob/HEAD/docs/guide.md",
        "https://github.com/acme/tool/blob/HEAD/docs/api%20notes.rst",
    ]


def test_missing_release_and_docs_give_no_urls() -> None:
    lookup = GitHubReleaseAndDocsLookup(_github({}))
    assert lookup.urls(_repo()) == []


def test_max_docs_limits_the_docs_urls() -> None:
    provider = _github({"/repos/acme/tool/contents/docs": (200, DOCS)})
    lookup = GitHubReleaseAndDocsLookup(provider, max_docs=1)
    assert lookup.urls(_repo()) == [
        "https://github.com/acme/tool/blob/HEAD/docs/guide.md"
    ]


def test_applies_only_to_github_repository_results() -> None:
    lookup = GitHubReleaseAndDocsLookup(_github({}))
    paper = SearchResult(
        provider="arxiv",
        title="p",
        url="https://arxiv.org/abs/2401.00001",
        origin="arxiv:2401.00001",
        source_type=SourceType.PREPRINT,
        published_on=None,
        snippet="",
    )
    assert lookup.applies(_repo())
    assert not lookup.applies(paper)
    assert not lookup.applies(_repo("https://github.com/acme/tool/tree/main"))


def test_negative_max_docs_is_refused() -> None:
    with pytest.raises(ValueError, match="max_docs"):
        GitHubReleaseAndDocsLookup(_github({}), max_docs=-1)


class _Ingest:
    def __init__(self) -> None:
        self.urls: list[str] = []

    def __call__(self, result, url, budget):
        self.urls.append(url)
        uid: UUID = uuid5(NAMESPACE_URL, f"test-evidence/{url}")
        return IngestOutcome(evidence_ids=(uid,), budget=budget.charge(Usage(calls=1)))


def test_scholarly_worker_ingests_release_and_docs_of_a_found_repository() -> None:
    provider = _github(
        {
            "/repos/acme/tool/releases/latest": (200, RELEASE),
            "/repos/acme/tool/contents/docs": (200, DOCS[:1]),
        }
    )
    search = FakeSearchProvider({QUERY: [_repo()]}, name="github")
    registry = ProviderRegistry([ProviderEntry(provider=search)])
    ingest = _Ingest()
    worker = scholarly_worker(
        registry=registry,
        ingest=ingest,
        bounds=Bounds(max_steps=20, max_calls=20),
        lookups=(GitHubReleaseAndDocsLookup(provider),),
    )
    run = worker.run(
        WorkerTask(investigation_id=uuid4(), claim_id=None, query=QUERY),
        budget=_budget(),
    )

    assert ingest.urls == [
        REPO,
        "https://github.com/acme/tool/releases/tag/v2.1",
        "https://github.com/acme/tool/blob/HEAD/docs/guide.md",
    ]
    assert run.gaps == ()
