from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.fake import FakeSearchProvider


def test_returns_scripted_results_and_records_queries() -> None:
    result = SearchResult(
        provider="fake",
        title="Paper",
        url="https://example.org/p",
        origin="https://example.org/p",
        source_type=SourceType.PREPRINT,
        published_on=None,
        snippet="abstract",
    )
    provider = FakeSearchProvider({"known": [result]})

    assert provider.search("known") == [result]
    assert provider.search("unknown") == []
    assert provider.calls == ["known", "unknown"]
