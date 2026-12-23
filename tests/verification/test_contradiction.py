import pytest

from substantiate.domain.enums import RelationshipType
from substantiate.verification.contradiction import Stance, detect

SUPPORTS = RelationshipType.SUPPORTS
PARTIAL = RelationshipType.PARTIALLY_SUPPORTS
CONTRADICTS = RelationshipType.CONTRADICTS
NEUTRAL = RelationshipType.CONTEXTUALIZES


def test_support_and_contradiction_from_different_works_is_contested() -> None:
    report = detect(
        [
            Stance("doi:10.1000/a", SUPPORTS),
            Stance("doi:10.1000/b", CONTRADICTS),
        ]
    )
    assert report.contested
    assert report.supporting_works == {"doi:10.1000/a"}
    assert report.contradicting_works == {"doi:10.1000/b"}


def test_mirrors_of_one_work_count_once() -> None:
    report = detect(
        [
            Stance("https://www.example.org/paper/", SUPPORTS),
            Stance("https://example.org/paper", SUPPORTS),
            Stance("https://example.org/paper/", SUPPORTS),
        ]
    )
    assert len(report.supporting_works) == 1


def test_preprint_and_paper_are_one_work_through_aliases() -> None:
    aliases = {"doi:10.1000/journal": "arxiv:2401.00001"}
    report = detect(
        [
            Stance("arxiv:2401.00001", SUPPORTS),
            Stance("doi:10.1000/journal", CONTRADICTS),
        ],
        aliases=aliases,
    )
    # Both stances resolve to one work, so it appears on both sides.
    assert report.supporting_works == {"arxiv:2401.00001"}
    assert report.contradicting_works == {"arxiv:2401.00001"}


def test_partial_support_counts_as_support() -> None:
    report = detect(
        [
            Stance("arxiv:2401.00001", PARTIAL),
            Stance("arxiv:2402.00002", CONTRADICTS),
        ]
    )
    assert report.contested


@pytest.mark.parametrize("neutral", [NEUTRAL, RelationshipType.DOES_NOT_ADDRESS])
def test_neutral_relationships_are_not_counted(neutral: RelationshipType) -> None:
    report = detect(
        [
            Stance("arxiv:2401.00001", SUPPORTS),
            Stance("arxiv:2402.00002", neutral),
        ]
    )
    assert not report.contested
    assert report.contradicting_works == frozenset()


def test_one_work_on_both_sides_is_reported_as_contested() -> None:
    report = detect(
        [
            Stance("arxiv:2401.00001", SUPPORTS),
            Stance("arxiv:2401.00001", CONTRADICTS),
        ]
    )
    assert report.contested


def test_no_stances_is_not_contested() -> None:
    assert not detect([]).contested
