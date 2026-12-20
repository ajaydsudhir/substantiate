import pytest

from substantiate.evaluation.bbox import best_iou, iou


def test_identical_boxes_have_iou_one() -> None:
    assert iou((0, 0, 10, 10), (0, 0, 10, 10)) == pytest.approx(1.0)


def test_disjoint_boxes_have_iou_zero() -> None:
    assert iou((0, 0, 10, 10), (20, 20, 30, 30)) == 0.0


def test_partial_overlap_is_intersection_over_union() -> None:
    # Intersection 5x10 = 50. Union 100 + 100 - 50 = 150.
    assert iou((0, 0, 10, 10), (5, 0, 15, 10)) == pytest.approx(50 / 150)


def test_touching_edges_have_no_overlap() -> None:
    assert iou((0, 0, 10, 10), (10, 0, 20, 10)) == 0.0


def test_best_iou_picks_the_closest_gold_box() -> None:
    gold = [(50, 50, 60, 60), (0, 0, 10, 10)]

    assert best_iou((0, 0, 10, 10), gold) == pytest.approx(1.0)


def test_best_iou_with_no_gold_boxes_is_zero() -> None:
    assert best_iou((0, 0, 10, 10), []) == 0.0
