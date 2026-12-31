"""The `domain` Scout route: search the add-on sources of the task's domains (ADR 0029).

Each provider belongs to one domain. For a task, only providers whose domain the
interpret step chose are searched. Results go through the same search-and-ingest
path as the scholarly route, so they are stored and cited the same way.
"""

from collections.abc import Sequence

from substantiate.agents.interfaces import Bounds, Worker, WorkerRun, WorkerTask
from substantiate.agents.scholarly import scholarly_worker
from substantiate.agents.search_ingest import Ingest
from substantiate.agents.series_choice import choose_series
from substantiate.domain.budget import Budget
from substantiate.llm.types import LLMClient
from substantiate.retrieval.interfaces import SearchProvider, SearchResult
from substantiate.retrieval.providers.registry import ProviderEntry, ProviderRegistry
from substantiate.retrieval.providers.statistics import CuratedProvider, countries_in
from substantiate.sources.descriptor import Domain


class _Fixed:
    """A provider that returns results already fetched (the model's chosen series)."""

    def __init__(self, name: str, results: list[SearchResult]) -> None:
        self.name = name
        self._results = results

    def search(self, query: str) -> list[SearchResult]:
        return list(self._results)


class DomainRoute:
    """A Scout route over domain providers. It keeps no state between tasks."""

    name = "domain"

    def __init__(
        self,
        providers: Sequence[tuple[Domain, SearchProvider]],
        *,
        ingest: Ingest,
        bounds: Bounds,
        client: LLMClient | None = None,
    ) -> None:
        self._providers = tuple(providers)
        self._ingest = ingest
        self._bounds = bounds
        self._client = client

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        selected = [
            provider for domain, provider in self._providers if domain in task.domains
        ]
        entries = [ProviderEntry(provider) for provider in selected]
        if self._client is not None:
            budget, chosen = _choose(self._client, task, selected, budget)
            if chosen is not None:
                # No curated series matched by keyword, so they add nothing; the
                # model's pick replaces them (names must be unique in the registry).
                entries = [
                    ProviderEntry(provider)
                    for provider in selected
                    if not isinstance(provider, CuratedProvider)
                ]
                entries.append(ProviderEntry(chosen))
        # An empty registry gives an empty bundle with a gap, as any route does.
        worker: Worker = scholarly_worker(
            registry=ProviderRegistry(entries),
            ingest=self._ingest,
            bounds=self._bounds,
        )
        return worker.run(task, budget=budget)


def _choose(
    client: LLMClient,
    task: WorkerTask,
    selected: Sequence[SearchProvider],
    budget: Budget,
) -> tuple[Budget, SearchProvider | None]:
    """Model fallback (task 8.4). When no curated series matches a question that
    names a country, the model picks one from the curated list of the chosen domains.
    Its call is charged to the returned budget, which the worker then uses, so the
    spend is recorded."""
    curated = [p for p in selected if isinstance(p, CuratedProvider)]
    if not curated or any(p.matches(task.query) for p in curated):
        return budget, None
    # Gate: a question that names no country is not sent to the model (cost).
    if not countries_in(task.query):
        return budget, None
    options = [option for provider in curated for option in provider.options()]
    code, budget = choose_series(client, task.query, options, budget=budget)
    if code is None:
        return budget, None
    owner = next(p for p in curated if code in {c for c, _ in p.options()})
    return budget, _Fixed(owner.name, owner.search_chosen(task.query, code))
