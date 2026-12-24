"""Each limit stops each worker: step, call, domain and budget."""

from datetime import date
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid4, uuid5

import pytest

from substantiate.agents.interfaces import Bounds, VisualCandidate, WorkerTask
from substantiate.agents.multimodal import MultimodalWorker
from substantiate.agents.scholarly import scholarly_worker
from substantiate.agents.search_ingest import IngestOutcome
from substantiate.agents.web import web_worker
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.enums import SourceType
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.fake import FakeSearchProvider
from substantiate.retrieval.providers.registry import ProviderEntry, ProviderRegistry

QUERY = "tool X release notes"


def _budget(max_calls: int = 100, max_cost: str = "10") -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=100_000,
            max_cost_usd=Decimal(max_cost),
            max_calls=max_calls,
            max_seconds=1000.0,
        )
    )


def _result(url: str, provider: str = "tavily") -> SearchResult:
    return SearchResult(
        provider=provider,
        title=url,
        url=url,
        origin=url,
        source_type=SourceType.OTHER,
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


def _task() -> WorkerTask:
    return WorkerTask(investigation_id=uuid4(), claim_id=None, query=QUERY)


URLS = ["https://one.example/p", "https://two.example/p", "https://three.example/p"]


def _web(ingest: Ingest, bounds: Bounds):
    provider = FakeSearchProvider({QUERY: [_result(u) for u in URLS]})
    return web_worker(search=provider, ingest=ingest, bounds=bounds)


def _scholarly(ingest: Ingest, bounds: Bounds):
    provider = FakeSearchProvider(
        {QUERY: [_result(u, "openalex") for u in URLS]}, name="openalex"
    )
    registry = ProviderRegistry([ProviderEntry(provider=provider)])
    return scholarly_worker(registry=registry, ingest=ingest, bounds=bounds)


@pytest.mark.parametrize("build", [_web, _scholarly], ids=["web", "scholarly"])
def test_step_limit_stops_the_worker(build) -> None:
    ingest = Ingest()
    # Search takes the first step; one ingest fits in max_steps=2.
    run = build(ingest, Bounds(max_steps=2, max_calls=20)).run(
        _task(), budget=_budget()
    )
    assert len(ingest.urls) == 1
    assert run.gaps and run.gaps[-1].startswith("ingest stopped: step limit")


@pytest.mark.parametrize("build", [_web, _scholarly], ids=["web", "scholarly"])
def test_call_limit_stops_the_worker(build) -> None:
    ingest = Ingest()
    run = build(ingest, Bounds(max_steps=50, max_calls=2)).run(
        _task(), budget=_budget()
    )
    assert len(ingest.urls) == 1
    assert run.gaps[-1] == "ingest stopped: call limit 2 reached"


@pytest.mark.parametrize("build", [_web, _scholarly], ids=["web", "scholarly"])
def test_denied_domain_is_never_fetched(build) -> None:
    ingest = Ingest()
    bounds = Bounds(
        max_steps=50,
        max_calls=50,
        denied_domains=frozenset({"two.example"}),
    )
    run = build(ingest, bounds).run(_task(), budget=_budget())
    assert "https://two.example/p" not in ingest.urls
    assert ingest.urls == ["https://one.example/p", "https://three.example/p"]
    assert "domain not permitted" in run.gaps[0]


@pytest.mark.parametrize("build", [_web, _scholarly], ids=["web", "scholarly"])
def test_allow_list_refuses_hosts_outside_it(build) -> None:
    ingest = Ingest()
    bounds = Bounds(
        max_steps=50,
        max_calls=50,
        allowed_domains=frozenset({"one.example"}),
    )
    run = build(ingest, bounds).run(_task(), budget=_budget())
    assert ingest.urls == ["https://one.example/p"]
    assert len(run.gaps) == 2


@pytest.mark.parametrize("build", [_web, _scholarly], ids=["web", "scholarly"])
def test_budget_stops_the_worker_and_is_not_overspent(build) -> None:
    ingest = Ingest()
    run = build(ingest, Bounds(max_steps=50, max_calls=50)).run(
        _task(), budget=_budget(max_calls=2)
    )
    # The search takes one of the two calls, so the second fetch is attempted and
    # refused by the budget: it is recorded but stores nothing.
    assert len(ingest.urls) == 2
    assert run.gaps[-1] == "ingest stopped: budget exhausted"
    assert run.budget.spent.calls == 2
    assert len(run.bundle.evidence_ids) == 1


def test_multimodal_step_limit_stops_reads() -> None:
    completer = ScriptedCompleter(
        ['{"relevant": false, "reading": "", "bbox": null}'] * 3
    )
    client = StructuredClient(completer=completer, models={Tier.VISION: ("m",)})
    candidates = tuple(
        VisualCandidate(evidence_id=uuid4(), image=bytes([i])) for i in range(3)
    )
    worker = MultimodalWorker(client, bounds=Bounds(max_steps=2, max_calls=10))
    run = worker.run(
        WorkerTask(
            investigation_id=uuid4(),
            claim_id=None,
            query=QUERY,
            visual_candidates=candidates,
        ),
        budget=_budget(),
    )
    assert len(completer.calls) == 2
    assert run.gaps == ("read stopped: step limit 2 reached",)


def test_multimodal_call_limit_stops_reads() -> None:
    completer = ScriptedCompleter(
        ['{"relevant": false, "reading": "", "bbox": null}'] * 3
    )
    client = StructuredClient(completer=completer, models={Tier.VISION: ("m",)})
    candidates = tuple(
        VisualCandidate(evidence_id=uuid4(), image=bytes([i])) for i in range(3)
    )
    worker = MultimodalWorker(client, bounds=Bounds(max_steps=10, max_calls=1))
    run = worker.run(
        WorkerTask(
            investigation_id=uuid4(),
            claim_id=None,
            query=QUERY,
            visual_candidates=candidates,
        ),
        budget=_budget(),
    )
    assert len(completer.calls) == 1
    assert run.gaps == ("read stopped: call limit 1 reached",)
