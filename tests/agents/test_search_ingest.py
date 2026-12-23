from datetime import date
from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import httpx
import pytest

from substantiate.agents.interfaces import Bounds, WorkerTask
from substantiate.agents.search_ingest import (
    IngestOutcome,
    SearchIngestWorker,
    SearchReply,
)
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult

QUERY = "release notes for tool X"


def _budget() -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=10_000,
            max_cost_usd=Decimal("10"),
            max_calls=100,
            max_seconds=1000.0,
        )
    )


def _result(url: str, source_type: SourceType = SourceType.CODE_REPOSITORY):
    return SearchResult(
        provider="github",
        title=url,
        url=url,
        origin=url,
        source_type=source_type,
        published_on=date(2026, 1, 1),
        snippet="",
    )


def _id(url: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"test-evidence/{url}")


class Ingest:
    def __init__(self) -> None:
        self.urls: list[str] = []

    def __call__(self, result, url, budget):
        self.urls.append(url)
        budget = budget.charge(Usage(calls=1))
        return IngestOutcome(evidence_ids=(_id(url),), budget=budget)


class ReleaseLookup:
    """Adds one release URL for each repository result."""

    name = "release"

    def __init__(self) -> None:
        self.calls = 0

    def applies(self, result: SearchResult) -> bool:
        return result.source_type is SourceType.CODE_REPOSITORY

    def urls(self, result: SearchResult) -> list[str]:
        self.calls += 1
        return [f"{result.url}/releases/latest"]


class BrokenLookup:
    name = "broken"

    def applies(self, result: SearchResult) -> bool:
        return True

    def urls(self, result: SearchResult) -> list[str]:
        raise httpx.HTTPStatusError(
            "rate limited",
            request=httpx.Request("GET", "https://api.github.com/x"),
            response=httpx.Response(429),
        )


def _worker(
    results: list[SearchResult],
    ingest: Ingest,
    *,
    lookups=(),
    bounds: Bounds | None = None,
) -> SearchIngestWorker:
    return SearchIngestWorker(
        name="code",
        search=lambda query: SearchReply(results=results),
        url_for=lambda result: result.url,
        ingest=ingest,
        bounds=bounds or Bounds(max_steps=20, max_calls=20),
        lookups=lookups,
    )


def _task() -> WorkerTask:
    return WorkerTask(investigation_id=uuid4(), claim_id=None, query=QUERY)


def test_lookup_urls_are_ingested_after_the_primary_url() -> None:
    repo = "https://github.com/o/r"
    ingest = Ingest()
    lookup = ReleaseLookup()
    run = _worker([_result(repo)], ingest, lookups=[lookup]).run(
        _task(), budget=_budget()
    )

    assert ingest.urls == [repo, f"{repo}/releases/latest"]
    assert lookup.calls == 1
    assert run.bundle.evidence_ids == (_id(repo), _id(f"{repo}/releases/latest"))


def test_lookup_does_not_run_for_results_it_does_not_apply_to() -> None:
    page = "https://docs.example/page"
    lookup = ReleaseLookup()
    ingest = Ingest()
    run = _worker([_result(page, SourceType.OTHER)], ingest, lookups=[lookup]).run(
        _task(), budget=_budget()
    )

    assert lookup.calls == 0
    assert ingest.urls == [page]
    assert run.gaps == ()


def test_failed_lookup_is_a_gap_and_the_primary_source_is_kept() -> None:
    repo = "https://github.com/o/r"
    ingest = Ingest()
    run = _worker([_result(repo)], ingest, lookups=[BrokenLookup()]).run(
        _task(), budget=_budget()
    )

    assert run.bundle.evidence_ids == (_id(repo),)
    assert run.gaps == ("broken lookup failed: HTTP 429",)


def test_lookup_counts_against_the_call_bound() -> None:
    repo = "https://github.com/o/r"
    ingest = Ingest()
    # Search (1) + primary ingest (2) fill max_calls=2, so the lookup is refused.
    run = _worker(
        [_result(repo)],
        ingest,
        lookups=[ReleaseLookup()],
        bounds=Bounds(max_steps=20, max_calls=2),
    ).run(_task(), budget=_budget())

    assert ingest.urls == [repo]
    assert run.gaps == ("release lookup stopped: call limit 2 reached",)


def test_duplicate_lookup_names_are_refused() -> None:
    with pytest.raises(ValueError, match="unique"):
        _worker([], Ingest(), lookups=[ReleaseLookup(), ReleaseLookup()])


def test_search_provider_gaps_are_passed_through() -> None:
    worker = SearchIngestWorker(
        name="scholarly",
        search=lambda query: SearchReply(results=[], gaps=("openalex: HTTP 503",)),
        url_for=lambda result: result.url,
        ingest=Ingest(),
        bounds=Bounds(max_steps=5, max_calls=5),
    )
    run = worker.run(_task(), budget=_budget())
    assert run.gaps == ("openalex: HTTP 503",)
    assert run.bundle.evidence_ids == ()


def test_search_is_refused_when_the_investigation_budget_is_spent() -> None:
    calls: list[str] = []

    def search(query: str) -> SearchReply:
        calls.append(query)
        return SearchReply(results=[_result("https://example.org/a")])

    spent = Budget(
        limits=Limits(
            max_tokens=10_000,
            max_cost_usd=Decimal("10"),
            max_calls=1,
            max_seconds=1000.0,
        ),
        spent=Usage(calls=1),
    )
    worker = SearchIngestWorker(
        name="web",
        search=search,
        url_for=lambda result: result.url,
        ingest=Ingest(),
        bounds=Bounds(max_steps=5, max_calls=5),
    )
    run = worker.run(_task(), budget=spent)

    assert calls == []
    assert run.gaps == ("search stopped: budget exhausted",)
    assert run.budget.spent.calls == 1


def test_lookup_is_refused_when_the_investigation_budget_runs_out() -> None:
    repo = "https://github.com/o/r"
    ingest = Ingest()
    # Search (1) and the primary ingest (1) use the whole call budget of 2.
    tight = Budget(
        limits=Limits(
            max_tokens=10_000,
            max_cost_usd=Decimal("10"),
            max_calls=2,
            max_seconds=1000.0,
        )
    )
    run = _worker(
        [_result(repo)],
        ingest,
        lookups=[ReleaseLookup()],
        bounds=Bounds(max_steps=20, max_calls=20),
    ).run(_task(), budget=tight)

    assert ingest.urls == [repo]
    assert run.gaps == ("release lookup stopped: budget exhausted",)
    assert run.budget.spent.calls == 2
