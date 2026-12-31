"""Search provider that reuses a finished search on a re-run (ADR 0024, 7.4).

Same idea as `llm.durable.DurableCompleter`: a worker that dies mid-node would search
again on the re-run. The results of a finished search are kept per investigation, and
the re-run reads them back. A cache hit does not spend a provider credit.
"""

import hashlib
from collections.abc import Callable
from typing import Protocol

from substantiate.llm.durable import CallStore
from substantiate.orchestration.snapshot import decode, encode
from substantiate.retrieval.interfaces import SearchResult, WebImage


class TextAndImageSearch(Protocol):
    """A provider that answers both calls the web worker makes."""

    name: str

    def search(self, query: str) -> list[SearchResult]: ...

    def search_images(self, query: str) -> list[WebImage]: ...


class DurableSearch:
    """Keys include the call kind, so text search and image search never share an
    answer, even for the same query."""

    def __init__(self, inner: TextAndImageSearch, store: CallStore) -> None:
        self._inner = inner
        self._store = store
        self.name = inner.name

    def search(self, query: str) -> list[SearchResult]:
        return self._cached("search", query, lambda: self._inner.search(query))

    def search_images(self, query: str) -> list[WebImage]:
        return self._cached("images", query, lambda: self._inner.search_images(query))

    def _cached[T](
        self, kind: str, query: str, fetch: Callable[[], list[T]]
    ) -> list[T]:
        key = hashlib.sha256(
            f"{kind}\0{self._inner.name}\0{query}".encode()
        ).hexdigest()
        cached = self._store.get(key)
        if cached is not None:
            restored: list[T] = decode(cached["results"])
            return restored
        results = fetch()
        self._store.put(key, {"results": encode(results)})
        return results
