"""Overlap between a predicted and a gold region on a page image."""

from collections.abc import Sequence

BBox = tuple[float, float, float, float]  # (x0, y0, x1, y1)


def area(box: BBox) -> float:
    x0, y0, x1, y1 = box
    return max(0.0, x1 - x0) * max(0.0, y1 - y0)


def iou(predicted: BBox, gold: BBox) -> float:
    """Intersection over union. 1.0 for identical boxes, 0.0 for disjoint ones."""
    ix0, iy0 = max(predicted[0], gold[0]), max(predicted[1], gold[1])
    ix1, iy1 = min(predicted[2], gold[2]), min(predicted[3], gold[3])
    intersection = area((ix0, iy0, ix1, iy1))
    union = area(predicted) + area(gold) - intersection
    if union == 0.0:
        return 0.0  # two degenerate boxes share no area
    return intersection / union


def best_iou(predicted: BBox, gold: Sequence[BBox]) -> float:
    """Highest IoU against any gold box on the same page; 0.0 if there are none."""
    return max((iou(predicted, box) for box in gold), default=0.0)
