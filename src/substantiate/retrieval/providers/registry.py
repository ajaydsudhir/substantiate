"""Provider registry for one investigation: order, call caps and failure isolation.

Free providers are called first, in the order they were registered. A paid
provider (Tavily) is called last, and only when the free providers returned fewer
than `min_free_results` results. Each provider has a call cap that counts across
all searches made through this registry. A provider that fails is recorded and
the search goes on with the others.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

import httpx

from substantiate.retrieval.interfaces import SearchProvider, SearchResult
from substantiate.retrieval.providers.base import CreditCapExceeded, ProviderError


@dataclass(frozen=True)
class ProviderEntry:
    provider: SearchProvider
    paid: bool = False
    max_calls: int = 10

    def __post_init__(self) -> None:
        if self.max_calls < 1:
            raise ValueError("max_calls must be at least 1")


@dataclass(frozen=True)
class ProviderFailure:
    provider: str
    reason: str


@dataclass(frozen=True)
class RegistrySearch:
    results: list[SearchResult]
    called: list[str]
    failures: list[ProviderFailure] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


class ProviderRegistry:
    def __init__(
        self, entries: Sequence[ProviderEntry], *, min_free_results: int = 5
    ) -> None:
        names = [entry.provider.name for entry in entries]
        if len(set(names)) != len(names):
            raise ValueError("provider names must be unique")
        if min_free_results < 0:
            raise ValueError("min_free_results must not be negative")
        # sorted() is stable: free providers keep their registration order.
        self._entries = sorted(entries, key=lambda entry: entry.paid)
        self._min_free = min_free_results
        self._calls = {name: 0 for name in names}

    def search(self, query: str) -> RegistrySearch:
        results: list[SearchResult] = []
        called: list[str] = []
        failures: list[ProviderFailure] = []
        skipped: list[str] = []
        free_results = 0
        for entry in self._entries:
            name = entry.provider.name
            if entry.paid and free_results >= self._min_free:
                skipped.append(name)
                continue
            if self._calls[name] >= entry.max_calls:
                skipped.append(name)
                continue
            self._calls[name] += 1
            called.append(name)
            try:
                found = entry.provider.search(query)
            except (ProviderError, CreditCapExceeded, httpx.HTTPError) as error:
                failures.append(ProviderFailure(provider=name, reason=_reason(error)))
                continue
            results.extend(found)
            if not entry.paid:
                free_results += len(found)
        return RegistrySearch(
            results=results, called=called, failures=failures, skipped=skipped
        )


def _reason(error: Exception) -> str:
    # Only the type and the status are kept: messages can carry URLs or keys.
    if isinstance(error, httpx.HTTPStatusError):
        return f"HTTP {error.response.status_code}"
    return type(error).__name__
