from datetime import date
from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import pytest

from substantiate.agents.interfaces import Bounds, WorkerTask
from substantiate.agents.search_ingest import IngestError, IngestOutcome
from substantiate.agents.web import web_worker
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.enums import SourceType
from substantiate.ingestion.fetcher import TransportFailure
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import ProviderError
from substantiate.retrieval.providers.fake import FakeSearchProvider

QUERY = "what does tool X support"


def _budget(max_calls: int = 100) -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=10_000,
            max_cost_usd=Decimal("10"),
            max_calls=max_calls,
            max_seconds=1000.0,
        )
    )


def _result(url: str) -> SearchResult:
    return SearchResult(
        provider="tavily",
        title=url,
        url=url,
        origin=url,
        source_type=SourceType.OTHER,
        published_on=date(2026, 1, 1),
        snippet="",
    )


def _evidence_for(url: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"test-evidence/{url}")


class RecordingIngest:
    """Stores one fake evidence id per url. Charges one call, like a real ingest."""

    def __init__(self, *, fail: dict[str, Exception] | None = None) -> None:
        self.fail = fail or {}
        self.urls: list[str] = []

    def __call__(self, result: SearchResult, url: str, budget: Budget) -> IngestOutcome:
        self.urls.append(url)
        if url in self.fail:
            raise self.fail[url]
        budget = budget.reserve(Usage(calls=1, cost_usd=Decimal("0.001")))
        return IngestOutcome(evidence_ids=(_evidence_for(url),), budget=budget)


class FailingSearch:
    name = "tavily"

    def __init__(self, error: Exception) -> None:
        self._error = error

    def search(self, query: str) -> list[SearchResult]:
        raise self._error


def _task() -> WorkerTask:
    return WorkerTask(investigation_id=uuid4(), claim_id=None, query=QUERY)


def _worker(
    urls: list[str],
    ingest: RecordingIngest,
    *,
    bounds: Bounds | None = None,
    max_results: int = 5,
    search_error: Exception | None = None,
):
    provider = (
        FailingSearch(search_error)
        if search_error is not None
        else FakeSearchProvider({QUERY: [_result(u) for u in urls]})
    )
    return web_worker(
        search=provider,
        ingest=ingest,
        bounds=bounds or Bounds(max_steps=20, max_calls=20),
        max_results=max_results,
    )


def test_stores_every_permitted_result_and_charges_the_budget() -> None:
    ingest = RecordingIngest()
    urls = ["https://a.example/x", "https://b.example/y"]
    run = _worker(urls, ingest).run(_task(), budget=_budget())

    assert run.bundle.worker == "web"
    assert run.bundle.evidence_ids == tuple(_evidence_for(u) for u in urls)
    assert run.gaps == ()
    assert run.budget.spent.calls == 3  # one search, then one ingest per result


def test_denied_domain_is_never_fetched_and_is_recorded() -> None:
    ingest = RecordingIngest()
    bounds = Bounds(
        max_steps=20,
        max_calls=20,
        denied_domains=frozenset({"blocked.example"}),
    )
    run = _worker(
        ["https://blocked.example/x", "https://ok.example/y"], ingest, bounds=bounds
    ).run(_task(), budget=_budget())

    assert ingest.urls == ["https://ok.example/y"]
    assert run.bundle.evidence_ids == (_evidence_for("https://ok.example/y"),)
    assert run.gaps == ("tavily: domain not permitted",)


def test_failed_fetch_is_one_gap_and_the_run_goes_on() -> None:
    bad, good = "https://bad.example/x", "https://good.example/y"
    ingest = RecordingIngest(fail={bad: TransportFailure("timeout")})
    run = _worker([bad, good], ingest).run(_task(), budget=_budget())

    assert run.bundle.evidence_ids == (_evidence_for(good),)
    assert run.gaps == ("tavily: TransportFailure",)


def test_parse_failure_is_one_gap() -> None:
    bad, good = "https://pdf.example/x", "https://ok.example/y"
    ingest = RecordingIngest(fail={bad: IngestError("cannot parse")})
    run = _worker([bad, good], ingest).run(_task(), budget=_budget())

    assert run.bundle.evidence_ids == (_evidence_for(good),)
    assert run.gaps == ("tavily: IngestError",)


def test_step_limit_stops_ingest_and_keeps_stored_evidence() -> None:
    urls = [f"https://s{i}.example/p" for i in range(3)]
    ingest = RecordingIngest()
    # One search step plus one ingest step fills max_steps=2.
    run = _worker(urls, ingest, bounds=Bounds(max_steps=2, max_calls=20)).run(
        _task(), budget=_budget()
    )

    assert ingest.urls == [urls[0]]
    assert run.bundle.evidence_ids == (_evidence_for(urls[0]),)
    assert run.gaps == ("ingest stopped: step limit 2 reached",)


def test_call_limit_counts_the_search_too() -> None:
    urls = [f"https://c{i}.example/p" for i in range(3)]
    ingest = RecordingIngest()
    # Search is a costly call, so max_calls=2 allows one ingest.
    run = _worker(urls, ingest, bounds=Bounds(max_steps=20, max_calls=2)).run(
        _task(), budget=_budget()
    )

    assert len(ingest.urls) == 1
    assert run.gaps == ("ingest stopped: call limit 2 reached",)


def test_budget_exhaustion_stops_the_run_and_keeps_spent_budget() -> None:
    urls = ["https://m1.example/p", "https://m2.example/p", "https://m3.example/p"]
    ingest = RecordingIngest()
    # The search and the first ingest use the two allowed calls; the second ingest
    # is refused by the budget.
    run = _worker(urls, ingest).run(_task(), budget=_budget(max_calls=2))

    assert ingest.urls == urls[:2]
    assert run.bundle.evidence_ids == (_evidence_for(urls[0]),)
    assert run.gaps == ("ingest stopped: budget exhausted",)
    assert run.budget.spent.calls == 2


def test_search_failure_gives_an_empty_bundle_and_a_gap() -> None:
    ingest = RecordingIngest()
    run = _worker([], ingest, search_error=ProviderError("HTTP 500 body")).run(
        _task(), budget=_budget()
    )

    assert run.bundle.evidence_ids == ()
    assert run.gaps == ("search failed: ProviderError",)
    assert ingest.urls == []


def test_empty_search_is_a_valid_empty_bundle() -> None:
    run = _worker([], RecordingIngest()).run(_task(), budget=_budget())
    assert run.bundle.evidence_ids == ()
    assert run.gaps == ()


def test_repeated_url_is_fetched_once() -> None:
    url = "https://dup.example/p"
    ingest = RecordingIngest()
    run = _worker([url, url], ingest).run(_task(), budget=_budget())

    assert ingest.urls == [url]
    assert run.bundle.evidence_ids == (_evidence_for(url),)


def test_only_max_results_are_ingested() -> None:
    urls = [f"https://r{i}.example/p" for i in range(4)]
    ingest = RecordingIngest()
    _worker(urls, ingest, max_results=2).run(_task(), budget=_budget())
    assert ingest.urls == urls[:2]


def test_max_results_must_be_positive() -> None:
    with pytest.raises(ValueError, match="max_results"):
        _worker([], RecordingIngest(), max_results=0)
