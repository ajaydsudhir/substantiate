import pytest

from substantiate.domain.enums import SourceTier, SourceType
from substantiate.domain.tiering import _BY_TYPE, assign_tier


@pytest.mark.parametrize(
    ("source_type", "expected"),
    [
        (SourceType.PEER_REVIEWED_PAPER, SourceTier.PRIMARY),
        (SourceType.PREPRINT, SourceTier.PRIMARY),
        (SourceType.OFFICIAL_DOCUMENTATION, SourceTier.PRIMARY),
        (SourceType.OFFICIAL_REPORT, SourceTier.PRIMARY),
        (SourceType.CODE_REPOSITORY, SourceTier.PRIMARY),
        (SourceType.NEWS_ARTICLE, SourceTier.SECONDARY),
        (SourceType.BLOG_POST, SourceTier.TERTIARY),
        (SourceType.WIKI_ARTICLE, SourceTier.TERTIARY),
        (SourceType.FORUM_POST, SourceTier.TERTIARY),
        (SourceType.SOCIAL_POST, SourceTier.TERTIARY),
        (SourceType.OTHER, SourceTier.UNRATED),
    ],
)
def test_type_maps_to_tier(source_type: SourceType, expected: SourceTier) -> None:
    assert assign_tier(source_type, "https://example.org/page").tier is expected


def test_every_source_type_has_a_rule() -> None:
    assert set(_BY_TYPE) == set(SourceType)


def test_rationale_is_stated_for_every_type() -> None:
    for source_type in SourceType:
        assert assign_tier(source_type, "https://example.org").rationale


def test_unknown_type_with_doi_origin_is_secondary() -> None:
    decision = assign_tier(SourceType.OTHER, "https://doi.org/10.1000/abc")

    assert decision.tier is SourceTier.SECONDARY
    assert "scholarly identifier" in decision.rationale


def test_unknown_type_with_arxiv_origin_is_secondary() -> None:
    assert (
        assign_tier(SourceType.OTHER, "arXiv:2101.00001").tier is SourceTier.SECONDARY
    )


def test_origin_does_not_lift_a_known_low_tier_type() -> None:
    # A blog post that links to a DOI is still an opinion piece.
    decision = assign_tier(SourceType.BLOG_POST, "https://doi.org/10.1000/abc")

    assert decision.tier is SourceTier.TERTIARY
