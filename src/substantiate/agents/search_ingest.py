"""Search, then fetch and ingest the top results. Web and scholarly workers use it.

Every search, lookup and ingest goes through a `ToolRegistry`, so the step and
call bounds hold. A result whose URL the bounds refuse is recorded as a gap and
not fetched. A failed fetch or parse is one gap; the worker goes on. A limit or
the budget ends the run; the evidence stored so far is returned with the gaps.

A lookup turns one search result into more URLs to read (for example, a
repository's latest release). It runs after the result's own URL is ingested,
so the primary source is stored even if a lookup fails.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

import httpx

from substantiate.agents.interfaces import Bounds, WorkerRun, WorkerTask
from substantiate.agents.tools import BoundExceeded, Tool, ToolRegistry
from substantiate.domain.budget import Budget, BudgetExceeded, Usage
from substantiate.domain.investigation import EvidenceBundle
from substantiate.ingestion.fetcher import FetchError
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import CreditCapExceeded, ProviderError


class IngestError(Exception):
    """Parsing or storing one document failed. The message is kept out of the gap."""


@dataclass(frozen=True)
class IngestOutcome:
    evidence_ids: tuple[UUID, ...]
    budget: Budget


@dataclass(frozen=True)
class SearchReply:
    results: list[SearchResult]
    gaps: tuple[str, ...] = ()  # failures inside the search itself, e.g. one provider


# (result, url to fetch, budget) -> evidence stored for that url and the budget after.
Ingest = Callable[[SearchResult, str, Budget], IngestOutcome]
Search = Callable[[str], SearchReply]


class Lookup(Protocol):
    """Extra URLs for one search result. Costly: it counts against the call bound."""

    name: str

    def applies(self, result: SearchResult) -> bool: ...

    def urls(self, result: SearchResult) -> list[str]: ...


_SEARCH_ERRORS = (ProviderError, CreditCapExceeded, httpx.HTTPError)


def _reason(error: Exception) -> str:
    # Type and status only: messages can carry URLs or keys.
    if isinstance(error, httpx.HTTPStatusError):
        return f"HTTP {error.response.status_code}"
    return type(error).__name__


class SearchIngestWorker:
    def __init__(
        self,
        *,
        name: str,
        search: Search,
        url_for: Callable[[SearchResult], str],
        ingest: Ingest,
        bounds: Bounds,
        lookups: Sequence[Lookup] = (),
        max_results: int = 5,
    ) -> None:
        if max_results < 1:
            raise ValueError("max_results must be at least 1")
        names = [lookup.name for lookup in lookups]
        if len(set(names)) != len(names):
            raise ValueError("lookup names must be unique")
        self.name = name
        self._search = search
        self._url_for = url_for
        self._ingest = ingest
        self._bounds = bounds
        self._lookups = tuple(lookups)
        self._max_results = max_results

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        tools: dict[str, Tool] = {
            "search": Tool(self._search, costly=True),
            "ingest": Tool(self._ingest, costly=True),
        }
        for lookup in self._lookups:
            tools[f"lookup:{lookup.name}"] = Tool(lookup.urls, costly=True)
        registry = ToolRegistry(tools, allowed=tuple(tools), bounds=self._bounds)

        gaps: list[str] = []
        stored: list[UUID] = []
        try:
            budget = budget.reserve(Usage(calls=1))
            reply = registry.call("search", task.query)
        except BudgetExceeded:
            gaps.append("search stopped: budget exhausted")
            return self._finish(task, stored, gaps, budget, searched=0)
        except BoundExceeded as error:
            gaps.append(f"search stopped: {error}")
            return self._finish(task, stored, gaps, budget, searched=0)
        except _SEARCH_ERRORS as error:
            gaps.append(f"search failed: {_reason(error)}")
            return self._finish(task, stored, gaps, budget, searched=0)
        gaps.extend(reply.gaps)

        seen: set[str] = set()
        stopped = False
        for result in reply.results[: self._max_results]:
            budget, stopped = self._take(
                registry, result, self._url_for(result), budget, stored, gaps, seen
            )
            for lookup in self._lookups:
                if stopped:
                    break
                if not lookup.applies(result):
                    continue
                try:
                    budget = budget.reserve(Usage(calls=1))
                    extra = registry.call(f"lookup:{lookup.name}", result)
                except BudgetExceeded:
                    gaps.append(f"{lookup.name} lookup stopped: budget exhausted")
                    stopped = True
                    break
                except BoundExceeded as error:
                    gaps.append(f"{lookup.name} lookup stopped: {error}")
                    stopped = True
                    break
                except _SEARCH_ERRORS as error:
                    gaps.append(f"{lookup.name} lookup failed: {_reason(error)}")
                    continue
                for url in extra:
                    budget, stopped = self._take(
                        registry, result, url, budget, stored, gaps, seen
                    )
                    if stopped:
                        break
            if stopped:
                break

        return self._finish(task, stored, gaps, budget, searched=len(reply.results))

    def _take(
        self,
        registry: ToolRegistry,
        result: SearchResult,
        url: str,
        budget: Budget,
        stored: list[UUID],
        gaps: list[str],
        seen: set[str],
    ) -> tuple[Budget, bool]:
        """Ingest one URL. Returns the budget after it and whether the run must stop."""
        if url in seen:
            return budget, False
        seen.add(url)
        if not self._bounds.permits_url(url):
            gaps.append(f"{result.provider}: domain not permitted")
            return budget, False
        try:
            outcome = registry.call("ingest", result, url, budget)
        except BoundExceeded as error:
            gaps.append(f"ingest stopped: {error}")
            return budget, True
        except BudgetExceeded as error:
            gaps.append("ingest stopped: budget exhausted")
            return error.budget or budget, True
        except (FetchError, IngestError) as error:
            gaps.append(f"{result.provider}: {type(error).__name__}")
            return budget, False
        stored.extend(outcome.evidence_ids)
        return outcome.budget, False

    def _finish(
        self,
        task: WorkerTask,
        stored: list[UUID],
        gaps: list[str],
        budget: Budget,
        *,
        searched: int,
    ) -> WorkerRun:
        unique = tuple(dict.fromkeys(stored))  # keep first-seen order
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=self.name,
            evidence_ids=unique,
            rationale=(
                f"{len(unique)} stored from {searched} search results; {len(gaps)} gaps"
            ),
        )
        return WorkerRun(bundle=bundle, budget=budget, gaps=tuple(gaps))
