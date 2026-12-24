from collections.abc import Sequence
from decimal import Decimal

from substantiate.agents.search_ingest import IngestError, IngestOutcome
from substantiate.domain.budget import Budget, Usage
from substantiate.domain.enums import SourceType
from substantiate.ingestion.seed import SEED_PAGES, SeedPage, seed
from substantiate.retrieval.interfaces import SearchResult


class RecordingIngest:
    """Stands in for make_web_ingest: stores nothing, records each call."""

    def __init__(self, *, fail_on: Sequence[str] = ()) -> None:
        self._fail_on = set(fail_on)
        self.calls: list[tuple[SearchResult, str, Budget]] = []

    def __call__(self, result: SearchResult, url: str, budget: Budget) -> IngestOutcome:
        self.calls.append((result, url, budget))
        if url in self._fail_on:
            raise IngestError("page is not HTML")
        return IngestOutcome(evidence_ids=(), budget=budget.reserve(Usage(calls=1)))


PAGES = (
    SeedPage("https://en.wikipedia.org/wiki/Backpropagation", SourceType.WIKI_ARTICLE),
    SeedPage(
        "https://www.nist.gov/itl/ai-risk-management-framework",
        SourceType.OFFICIAL_REPORT,
    ),
)


def test_each_page_is_ingested_once_as_a_search_result() -> None:
    ingest = RecordingIngest()

    outcomes = seed(PAGES, ingest=ingest)

    assert [o.url for o in outcomes] == [p.url for p in PAGES]
    assert all(o.reason is None for o in outcomes)
    result, url, _ = ingest.calls[0]
    assert url == PAGES[0].url
    assert result.origin == PAGES[0].url
    assert result.source_type is SourceType.WIKI_ARTICLE


def test_a_page_that_fails_is_reported_and_the_rest_still_load() -> None:
    ingest = RecordingIngest(fail_on=[PAGES[0].url])

    outcomes = seed(PAGES, ingest=ingest)

    assert outcomes[0].reason == "page is not HTML"
    assert outcomes[0].evidence_count is None
    assert outcomes[1].reason is None
    assert outcomes[1].evidence_count == 0
    assert len(ingest.calls) == 2


def test_no_pages_means_no_calls() -> None:
    ingest = RecordingIngest()

    assert seed((), ingest=ingest) == []
    assert ingest.calls == []


def test_the_budget_has_no_model_spend() -> None:
    ingest = RecordingIngest()

    seed(PAGES, ingest=ingest)

    assert ingest.calls[0][2].limits.max_cost_usd == Decimal("0.01")


def test_the_shipped_list_is_https_unique_and_small() -> None:
    urls = [page.url for page in SEED_PAGES]

    assert 5 <= len(SEED_PAGES) <= 12
    assert len(set(urls)) == len(urls)
    assert all(url.startswith("https://") for url in urls)
