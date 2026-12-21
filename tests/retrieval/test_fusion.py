from uuid import UUID

import pytest

from substantiate.retrieval.fusion import reciprocal_rank_fusion

A = UUID(int=1)
B = UUID(int=2)
C = UUID(int=3)
D = UUID(int=4)
X = UUID(int=5)
Y = UUID(int=6)


def test_hand_computed_scores_with_k_60() -> None:
    # a: 1/61 + 1/62, b: 1/62 + 1/61, c: 1/63, d: 1/63
    fused = reciprocal_rank_fusion([[A, B, C], [B, A, D]])

    ids = [doc for doc, _ in fused]
    scores = dict(fused)
    assert ids == [A, B, C, D]  # a and b tie; first seen (a) comes first
    assert scores[A] == pytest.approx(1 / 61 + 1 / 62)
    assert scores[B] == pytest.approx(1 / 61 + 1 / 62)
    assert scores[C] == pytest.approx(1 / 63)
    assert scores[D] == pytest.approx(1 / 63)


def test_document_in_two_lists_beats_one_that_is_top_in_one() -> None:
    # x is second in one list and first in the other; y is first in one only.
    fused = reciprocal_rank_fusion([[X], [Y, X]])

    assert [doc for doc, _ in fused] == [X, Y]


def test_duplicate_within_one_list_counts_once_at_first_rank() -> None:
    fused = dict(reciprocal_rank_fusion([[A, A, B]]))

    assert fused[A] == pytest.approx(1 / 61)
    assert fused[B] == pytest.approx(1 / 63)


def test_no_rankings_gives_no_output() -> None:
    assert reciprocal_rank_fusion([]) == []
    assert reciprocal_rank_fusion([[], []]) == []


def test_custom_k_changes_the_weights() -> None:
    fused = dict(reciprocal_rank_fusion([[A]], k=1))

    assert fused[A] == pytest.approx(1 / 2)


def test_k_below_one_is_rejected() -> None:
    with pytest.raises(ValueError, match="k must be at least 1"):
        reciprocal_rank_fusion([[A]], k=0)
