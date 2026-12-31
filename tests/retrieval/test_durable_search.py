from datetime import date
from typing import Any

from substantiate.domain.enums import SourceType
from substantiate.retrieval.durable import DurableSearch
from substantiate.retrieval.interfaces import SearchResult, WebImage


class CountingProvider:
    name = "tavily"

    def __init__(self) -> None:
        self.text_calls = 0
        self.image_calls = 0

    def search(self, query: str) -> list[SearchResult]:
        self.text_calls += 1
        return [
            SearchResult(
                provider=self.name,
                title="Annual report",
                url="https://example.org/report",
                origin="https://example.org/report",
                source_type=SourceType.OFFICIAL_REPORT,
                published_on=date(2026, 2, 1),
                snippet=f"result for {query}",
            )
        ]

    def search_images(self, query: str) -> list[WebImage]:
        self.image_calls += 1
        return [
            WebImage(
                url="https://example.org/chart.png",
                description="chart",
                page_url="https://example.org/report",
            )
        ]


class DictStore:
    def __init__(self) -> None:
        self.data: dict[str, dict[str, Any]] = {}

    def get(self, key: str) -> dict[str, Any] | None:
        return self.data.get(key)

    def put(self, key: str, payload: dict[str, Any]) -> None:
        self.data.setdefault(key, payload)


def test_repeat_search_is_served_from_cache_with_typed_results() -> None:
    inner = CountingProvider()
    search = DurableSearch(inner, DictStore())

    first = search.search("operating margin")
    second = search.search("operating margin")

    assert inner.text_calls == 1
    assert second == first
    assert second[0].published_on == date(2026, 2, 1)
    assert second[0].source_type is SourceType.OFFICIAL_REPORT


def test_text_and_image_searches_do_not_share_an_answer() -> None:
    inner = CountingProvider()
    search = DurableSearch(inner, DictStore())

    search.search("chart")
    images = search.search_images("chart")

    assert inner.image_calls == 1
    assert images[0].url == "https://example.org/chart.png"
