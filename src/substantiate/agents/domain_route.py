"""The `domain` Scout route: search the add-on sources of the task's domains (ADR 0029).

Each provider belongs to one domain. For a task, only providers whose domain the
interpret step chose are searched. Results go through the same search-and-ingest
path as the scholarly route, so they are stored and cited the same way.
"""

from collections.abc import Sequence

from substantiate.agents.interfaces import Bounds, Worker, WorkerRun, WorkerTask
from substantiate.agents.scholarly import scholarly_worker
from substantiate.agents.search_ingest import Ingest
from substantiate.domain.budget import Budget
from substantiate.retrieval.interfaces import SearchProvider
from substantiate.retrieval.providers.registry import ProviderEntry, ProviderRegistry
from substantiate.sources.descriptor import Domain


class DomainRoute:
    """A Scout route over domain providers. It keeps no state between tasks."""

    name = "domain"

    def __init__(
        self,
        providers: Sequence[tuple[Domain, SearchProvider]],
        *,
        ingest: Ingest,
        bounds: Bounds,
    ) -> None:
        self._providers = tuple(providers)
        self._ingest = ingest
        self._bounds = bounds

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        chosen = [
            ProviderEntry(provider)
            for domain, provider in self._providers
            if domain in task.domains
        ]
        # An empty registry gives an empty bundle with a gap, as any route does.
        worker: Worker = scholarly_worker(
            registry=ProviderRegistry(chosen),
            ingest=self._ingest,
            bounds=self._bounds,
        )
        return worker.run(task, budget=budget)
