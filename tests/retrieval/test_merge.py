from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.merge import merge_by_lineage


def _result(provider: str, origin: str, title: str = "T") -> SearchResult:
    return SearchResult(
        provider=provider,
        title=title,
        url=f"https://example.org/{provider}/{origin}",
        origin=origin,
        source_type=SourceType.PREPRINT,
        published_on=None,
        snippet="",
    )


def test_same_paper_from_several_providers_counts_once() -> None:
    merged = merge_by_lineage(
        [
            _result("arxiv", "arxiv:2403.00001", title="From arXiv"),
            # Providers already map arXiv's DOI to the arXiv id (canonical_origin).
            _result("semantic_scholar", "arxiv:2403.00001"),
            _result("openalex", "arxiv:2403.00001"),
        ]
    )

    assert len(merged) == 1
    assert merged[0].providers == ("arxiv", "semantic_scholar", "openalex")
    assert merged[0].result.title == "From arXiv"  # first copy is kept
    assert merged[0].lineage == "arxiv:2403.00001"


def test_distinct_works_are_kept_in_first_seen_order() -> None:
    merged = merge_by_lineage(
        [
            _result("crossref", "10.1000/b"),
            _result("arxiv", "arxiv:2401.00002"),
            _result("crossref", "10.1000/b"),
        ]
    )

    assert [m.providers for m in merged] == [("crossref",), ("arxiv",)]


def test_one_provider_returning_a_work_twice_lists_it_once() -> None:
    merged = merge_by_lineage([_result("github", "https://github.com/a/b")] * 2)

    assert merged[0].providers == ("github",)


def test_aliases_join_a_journal_doi_to_its_preprint() -> None:
    aliases = {"doi:10.1000/journal": "arxiv:2402.00003"}

    merged = merge_by_lineage(
        [
            _result("crossref", "10.1000/journal"),
            _result("arxiv", "arxiv:2402.00003"),
        ],
        aliases=aliases,
    )

    assert len(merged) == 1
    assert merged[0].providers == ("crossref", "arxiv")


def test_empty_input_gives_empty_output() -> None:
    assert merge_by_lineage([]) == []
