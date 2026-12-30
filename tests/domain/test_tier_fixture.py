"""Fixture: 30 sources with the tier a reviewer expects. Pins the tiering rules."""

import pytest

from substantiate.domain.enums import SourceTier as T
from substantiate.domain.enums import SourceType as S
from substantiate.domain.tiering import assign_tier

CASES = [
    # Primary: the original work, or the owner's own statement.
    (S.PEER_REVIEWED_PAPER, "doi:10.1000/a", T.PRIMARY),
    (S.PEER_REVIEWED_PAPER, "https://journal.example/p", T.PRIMARY),
    (S.PREPRINT, "arxiv:2501.00001", T.PRIMARY),
    (S.PREPRINT, "https://openalex.org/W1", T.PRIMARY),
    (S.OFFICIAL_DOCUMENTATION, "https://docs.example.org/api", T.PRIMARY),
    (S.OFFICIAL_DOCUMENTATION, "doi:10.1000/docs", T.PRIMARY),
    (S.OFFICIAL_REPORT, "https://www.sec.gov/Archives/x.htm", T.PRIMARY),
    (S.OFFICIAL_REPORT, "https://example.gov/annual.pdf", T.PRIMARY),
    (S.CODE_REPOSITORY, "https://github.com/owner/repo", T.PRIMARY),
    (S.CODE_REPOSITORY, "https://github.com/owner/repo/releases/v1", T.PRIMARY),
    # Secondary: a report or analysis of someone else's work.
    (S.NEWS_ARTICLE, "https://news.example.com/story", T.SECONDARY),
    (S.NEWS_ARTICLE, "https://news.example.com/doi:10.1000/x", T.SECONDARY),
    (S.NEWS_ARTICLE, "doi:10.1000/news", T.SECONDARY),
    (S.OTHER, "doi:10.1000/unknown-type", T.SECONDARY),
    (S.OTHER, "arxiv:2501.00002", T.SECONDARY),
    (S.OTHER, "https://example.org/doi:10.1/a", T.UNRATED),
    # Tertiary: summaries, opinion or unattributed text.
    (S.BLOG_POST, "https://blog.example.com/post", T.TERTIARY),
    (S.BLOG_POST, "doi:10.1000/blog", T.TERTIARY),
    (S.WIKI_ARTICLE, "https://en.wikipedia.org/wiki/Topic", T.TERTIARY),
    (S.WIKI_ARTICLE, "https://wiki.example.org/page", T.TERTIARY),
    (S.FORUM_POST, "https://forum.example.org/t/1", T.TERTIARY),
    (S.FORUM_POST, "https://community.example.com/q/2", T.TERTIARY),
    (S.SOCIAL_POST, "https://social.example.com/u/status/1", T.TERTIARY),
    (S.SOCIAL_POST, "https://social.example.com/u/status/2", T.TERTIARY),
    # Unrated: no basis to judge.
    (S.OTHER, "https://unknown.example.com/x", T.UNRATED),
    (S.OTHER, "https://unknown.example.com/y", T.UNRATED),
    (S.OTHER, "https://unknown.example.com/z", T.UNRATED),
    (S.OTHER, "https://unknown.example.com/w", T.UNRATED),
    (S.OTHER, "https://unknown.example.com/v", T.UNRATED),
    (S.OTHER, "https://unknown.example.com/u", T.UNRATED),
]


def test_fixture_has_thirty_sources() -> None:
    assert len(CASES) == 30


@pytest.mark.parametrize(("source_type", "origin", "tier"), CASES)
def test_tier_matches_the_reviewer_expectation(
    source_type: S, origin: str, tier: T
) -> None:
    assert assign_tier(source_type, origin).tier is tier
