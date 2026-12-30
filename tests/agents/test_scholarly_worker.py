from datetime import date
from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from substantiate.agents.interfaces import Bounds, WorkerTask
from substantiate.agents.scholarly import full_text_url, scholarly_worker
from substantiate.agents.search_ingest import IngestOutcome
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import ProviderError
from substantiate.retrieval.providers.fake import FakeSearchProvider
from substantiate.retrieval.providers.registry import ProviderEntry, ProviderRegistry

QUERY = "tool X context window"


def _budget() -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=10_000,
            max_cost_usd=Decimal("10"),
            max_calls=100,
            max_seconds=1000.0,
        )
    )


def _paper(
    url: str, provider: str, origin: str, full_text: str | None = None
) -> SearchResult:
    return SearchResult(
        provider=provider,
        title="paper",
        url=url,
        origin=origin,
        source_type=SourceType.PREPRINT,
        published_on=date(2025, 6, 1),
        snippet="",
        full_text_url=full_text,
    )


def _id(url: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"test-evidence/{url}")


class Ingest:
    def __init__(self) -> None:
        self.urls: list[str] = []

    def __call__(self, result, url, budget):
        self.urls.append(url)
        return IngestOutcome(
            evidence_ids=(_id(url),), budget=budget.charge(Usage(calls=1))
        )


class FailingProvider:
    name = "crossref"

    def search(self, query: str) -> list[SearchResult]:
        raise ProviderError("HTTP 503 with body text")


def _registry(*providers) -> ProviderRegistry:
    return ProviderRegistry([ProviderEntry(provider=p) for p in providers])


def test_arxiv_abstract_is_fetched_as_pdf_and_other_urls_as_they_are() -> None:
    arxiv = FakeSearchProvider(
        {
            QUERY: [
                _paper(
                    "https://arxiv.org/abs/2501.00001v2",
                    "arxiv",
                    "arxiv:2501.00001",
                    "https://arxiv.org/pdf/2501.00001",
                )
            ]
        },
        name="arxiv",
    )
    openalex = FakeSearchProvider(
        {
            QUERY: [
                _paper(
                    "https://journal.example/article/9",
                    "openalex",
                    "doi:10.1000/xyz",
                )
            ]
        },
        name="openalex",
    )
    ingest = Ingest()
    worker = scholarly_worker(
        registry=_registry(arxiv, openalex),
        ingest=ingest,
        bounds=Bounds(max_steps=20, max_calls=20),
    )
    run = worker.run(
        WorkerTask(investigation_id=uuid4(), claim_id=None, query=QUERY),
        budget=_budget(),
    )

    assert ingest.urls == [
        "https://arxiv.org/pdf/2501.00001",
        "https://journal.example/article/9",
    ]
    assert run.bundle.worker == "scholarly"
    assert len(run.bundle.evidence_ids) == 2
    assert run.gaps == ()


def test_failing_provider_is_a_gap_and_other_providers_still_answer() -> None:
    arxiv = FakeSearchProvider(
        {
            QUERY: [
                _paper(
                    "https://arxiv.org/abs/2501.00002",
                    "arxiv",
                    "arxiv:x",
                    "https://arxiv.org/pdf/2501.00002",
                )
            ]
        },
        name="arxiv",
    )
    ingest = Ingest()
    worker = scholarly_worker(
        registry=_registry(FailingProvider(), arxiv),
        ingest=ingest,
        bounds=Bounds(max_steps=20, max_calls=20),
    )
    run = worker.run(
        WorkerTask(investigation_id=uuid4(), claim_id=None, query=QUERY),
        budget=_budget(),
    )

    assert run.gaps == ("crossref: ProviderError",)
    assert ingest.urls == ["https://arxiv.org/pdf/2501.00002"]


def test_full_text_url_is_the_open_access_pdf_else_the_result_page() -> None:
    with_pdf = _paper(
        "https://journal.example/abc", "openalex", "x", "https://oa.example/a.pdf"
    )
    without = _paper("https://journal.example/abc", "openalex", "x")

    assert full_text_url(with_pdf) == "https://oa.example/a.pdf"
    assert full_text_url(without) == "https://journal.example/abc"
