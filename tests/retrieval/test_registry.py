import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import CreditCap, ProviderError
from substantiate.retrieval.providers.fake import FakeSearchProvider
from substantiate.retrieval.providers.registry import ProviderEntry, ProviderRegistry


def _result(provider: str, origin: str) -> SearchResult:
    return SearchResult(
        provider=provider,
        title=origin,
        url=f"https://example.org/{origin}",
        origin=origin,
        source_type=SourceType.PREPRINT,
        published_on=None,
        snippet="",
    )


class Failing:
    name = "broken"

    def search(self, query: str) -> list[SearchResult]:
        raise ProviderError("http://secret.example/path?api_key=KEY leaked")


def test_tavily_is_called_last_even_when_registered_first() -> None:
    tavily = FakeSearchProvider(name="tavily")
    free = FakeSearchProvider({"q": [_result("free", "a")]}, name="free")
    registry = ProviderRegistry(
        [
            ProviderEntry(tavily, paid=True),
            ProviderEntry(free),
        ],
        min_free_results=10,  # high enough that Tavily is not skipped
    )

    outcome = registry.search("q")

    assert outcome.called == ["free", "tavily"]


def test_paid_provider_is_skipped_when_free_results_are_enough() -> None:
    tavily = FakeSearchProvider(name="tavily")
    free = FakeSearchProvider(
        {"q": [_result("free", "a"), _result("free", "b")]}, name="free"
    )
    registry = ProviderRegistry(
        [ProviderEntry(free), ProviderEntry(tavily, paid=True)],
        min_free_results=2,
    )

    outcome = registry.search("q")

    assert outcome.called == ["free"]
    assert outcome.skipped == ["tavily"]
    assert tavily.calls == []


def test_paid_provider_runs_when_free_results_fall_short() -> None:
    tavily = FakeSearchProvider({"q": [_result("tavily", "t")]}, name="tavily")
    free = FakeSearchProvider({"q": [_result("free", "a")]}, name="free")
    registry = ProviderRegistry(
        [ProviderEntry(free), ProviderEntry(tavily, paid=True)],
        min_free_results=2,
    )

    outcome = registry.search("q")

    assert outcome.called == ["free", "tavily"]
    assert [r.origin for r in outcome.results] == ["a", "t"]


def test_a_failing_provider_does_not_stop_the_others() -> None:
    free = FakeSearchProvider({"q": [_result("free", "a")]}, name="free")
    registry = ProviderRegistry(
        [ProviderEntry(Failing()), ProviderEntry(free)],  # type: ignore[arg-type]
    )

    outcome = registry.search("q")

    assert [r.origin for r in outcome.results] == ["a"]
    assert [(f.provider, f.reason) for f in outcome.failures] == [
        ("broken", "ProviderError")
    ]
    # The failure reason never carries the message, which can hold a URL or key.
    assert "KEY" not in outcome.failures[0].reason


def test_http_status_is_recorded_as_a_short_reason() -> None:
    class Limited:
        name = "limited"

        def search(self, query: str) -> list[SearchResult]:
            request = httpx.Request("GET", "https://x.example/?api_key=KEY")
            raise httpx.HTTPStatusError(
                "boom",
                request=request,
                response=httpx.Response(429, request=request),
            )

    outcome = ProviderRegistry([ProviderEntry(Limited())]).search("q")  # type: ignore[arg-type]

    assert outcome.failures[0].reason == "HTTP 429"


def test_call_cap_counts_across_searches() -> None:
    free = FakeSearchProvider({"q": [_result("free", "a")]}, name="free")
    registry = ProviderRegistry([ProviderEntry(free, max_calls=2)])

    registry.search("q")
    registry.search("q")
    third = registry.search("q")

    assert free.calls == ["q", "q"]
    assert third.skipped == ["free"]
    assert third.results == []


def test_credit_cap_error_from_a_provider_is_a_failure_not_a_crash() -> None:
    class Spent:
        name = "spent"

        def search(self, query: str) -> list[SearchResult]:
            CreditCap(0).charge(1)
            return []

    outcome = ProviderRegistry([ProviderEntry(Spent())]).search("q")  # type: ignore[arg-type]

    assert outcome.failures[0].reason == "CreditCapExceeded"


def test_duplicate_names_and_bad_limits_are_rejected() -> None:
    one = FakeSearchProvider(name="same")
    two = FakeSearchProvider(name="same")
    with pytest.raises(ValueError, match="unique"):
        ProviderRegistry([ProviderEntry(one), ProviderEntry(two)])
    with pytest.raises(ValueError, match="max_calls"):
        ProviderEntry(one, max_calls=0)
    with pytest.raises(ValueError, match="min_free_results"):
        ProviderRegistry([], min_free_results=-1)
