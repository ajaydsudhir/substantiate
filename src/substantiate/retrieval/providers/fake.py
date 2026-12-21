"""Scripted search provider for tests and for pipeline runs without network."""

from collections.abc import Mapping, Sequence

from substantiate.retrieval.interfaces import SearchResult


class FakeSearchProvider:
    def __init__(
        self,
        results: Mapping[str, Sequence[SearchResult]] | None = None,
        *,
        name: str = "fake",
    ) -> None:
        self.name = name
        self._results = dict(results or {})
        self.calls: list[str] = []

    def search(self, query: str) -> list[SearchResult]:
        self.calls.append(query)
        return list(self._results.get(query, ()))
