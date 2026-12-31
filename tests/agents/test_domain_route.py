from datetime import date
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid4, uuid5

from substantiate.agents.domain_route import DomainRoute
from substantiate.agents.interfaces import Bounds, WorkerTask
from substantiate.agents.search_ingest import IngestOutcome
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.fake import FakeSearchProvider
from substantiate.sources.descriptor import Domain

QUERY = "revenue of tool X in 2024"
SEC_URL = "https://www.sec.gov/Archives/edgar/data/1/0000000001-24-000001/doc.htm"
LAW_URL = "https://www.courtlistener.com/opinion/1/x/"


def _budget() -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=100_000,
            max_cost_usd=Decimal("10"),
            max_calls=100,
            max_seconds=1000.0,
        )
    )


def _result(url: str, provider: str) -> SearchResult:
    return SearchResult(
        provider=provider,
        title=url,
        url=url,
        origin=url,
        source_type=SourceType.OFFICIAL_REPORT,
        published_on=date(2026, 1, 1),
        snippet="",
    )


class Ingest:
    def __init__(self) -> None:
        self.urls: list[str] = []

    def __call__(self, result, url, budget):
        self.urls.append(url)
        cost = Usage(calls=1, cost_usd=Decimal("0.001"))
        return IngestOutcome(
            evidence_ids=(uuid5(NAMESPACE_URL, url),), budget=budget.reserve(cost)
        )


def _route(ingest: Ingest) -> DomainRoute:
    finance = FakeSearchProvider(
        {QUERY: [_result(SEC_URL, "sec_edgar")]}, name="sec_edgar"
    )
    law = FakeSearchProvider(
        {QUERY: [_result(LAW_URL, "courtlistener")]}, name="courtlistener"
    )
    return DomainRoute(
        [(Domain.FINANCE, finance), (Domain.LAW, law)],
        ingest=ingest,
        bounds=Bounds(max_steps=50, max_calls=50),
    )


def _task(*domains: Domain) -> WorkerTask:
    return WorkerTask(
        investigation_id=uuid4(), claim_id=None, query=QUERY, domains=domains
    )


def test_only_providers_of_the_chosen_domains_are_searched() -> None:
    ingest = Ingest()

    _route(ingest).run(_task(Domain.FINANCE), budget=_budget())

    assert ingest.urls == [SEC_URL]


def test_no_chosen_domain_searches_nothing() -> None:
    ingest = Ingest()

    run = _route(ingest).run(_task(), budget=_budget())

    assert ingest.urls == []
    assert run is not None


def test_route_is_named_domain() -> None:
    assert _route(Ingest()).name == "domain"
