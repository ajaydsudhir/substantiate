from uuid import uuid4

from substantiate.domain.enums import SourceType
from substantiate.domain.evidence import Source
from substantiate.domain.independence import corroboration_count, lineage_key


def _source(origin: str, source_type: SourceType = SourceType.OTHER) -> Source:
    return Source(id=uuid4(), source_type=source_type, origin=origin)


def test_doi_spellings_of_one_work_share_a_key() -> None:
    keys = {
        lineage_key("10.1000/xyz123"),
        lineage_key("doi:10.1000/XYZ123"),
        lineage_key("https://doi.org/10.1000/xyz123"),
        lineage_key("https://dx.doi.org/10.1000/xyz123"),
    }

    assert keys == {"doi:10.1000/xyz123"}


def test_arxiv_versions_and_urls_share_a_key() -> None:
    keys = {
        lineage_key("arXiv:2101.00001v1"),
        lineage_key("2101.00001"),
        lineage_key("https://arxiv.org/pdf/2101.00001v2.pdf"),
        lineage_key("https://arxiv.org/abs/2101.00001"),
    }

    assert keys == {"arxiv:2101.00001"}


def test_url_mirrors_share_a_key() -> None:
    assert lineage_key("https://www.Example.org/report/") == lineage_key(
        "http://example.org/report"
    )


def test_different_works_have_different_keys() -> None:
    assert lineage_key("10.1000/aaa") != lineage_key("10.1000/bbb")


def test_preprint_and_paper_count_once_when_aliased() -> None:
    preprint = _source("arXiv:2101.00001", SourceType.PREPRINT)
    paper = _source("10.1000/journal.2024.7", SourceType.PEER_REVIEWED_PAPER)
    aliases = {lineage_key("10.1000/journal.2024.7"): lineage_key("arXiv:2101.00001")}

    assert corroboration_count([preprint, paper], aliases) == 1


def test_preprint_and_paper_count_twice_without_alias() -> None:
    preprint = _source("arXiv:2101.00001", SourceType.PREPRINT)
    paper = _source("10.1000/journal.2024.7", SourceType.PEER_REVIEWED_PAPER)

    assert corroboration_count([preprint, paper]) == 2


def test_paraphrased_copies_of_one_origin_count_once() -> None:
    # Same recorded origin, different publisher and type: a rewritten copy.
    original = _source("https://example.org/original", SourceType.OFFICIAL_REPORT)
    copy = Source(
        id=uuid4(),
        source_type=SourceType.BLOG_POST,
        origin="https://example.org/original",
        publisher="Some Blog",
    )

    assert corroboration_count([original, copy]) == 1


def test_corroboration_counts_distinct_origins() -> None:
    sources = [
        _source("10.1000/aaa"),
        _source("10.1000/bbb"),
        _source("https://example.org/ccc"),
    ]

    assert corroboration_count(sources) == 3
    assert corroboration_count([]) == 0


def test_arxiv_links_with_www_or_no_scheme_are_the_same_work() -> None:
    # Found by the failure-mode suite: these spellings used to count as two works.
    keys = {
        lineage_key("arxiv:2401.00001"),
        lineage_key("https://arxiv.org/abs/2401.00001"),
        lineage_key("https://www.arxiv.org/abs/2401.00001"),
        lineage_key("arxiv.org/pdf/2401.00001"),
        lineage_key("https://arxiv.org/abs/2401.00001v2"),
    }
    assert keys == {"arxiv:2401.00001"}
