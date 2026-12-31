"""Box checks for cited regions (task 9.4). Pure geometry, no model."""

import pytest

from substantiate.verification.citation import (
    inside_fraction_page,
    inside_page,
    overlaps_element,
)


@pytest.mark.parametrize(
    ("box", "ok"),
    [
        ((0.0, 0.0, 1.0, 1.0), True),
        ((0.1, 0.2, 0.5, 0.3), True),
        ((-0.01, 0.0, 0.5, 0.5), False),
        ((0.5, 0.0, 1.01, 0.5), False),
        ((0.5, 0.5, 0.5, 0.9), False),  # zero width
        ((0.0, 0.9, 0.5, 0.1), False),  # inverted height
    ],
)
def test_fraction_box_must_lie_on_the_image(
    box: tuple[float, float, float, float], ok: bool
) -> None:
    assert inside_fraction_page(box) is ok


def test_point_box_must_lie_on_the_page() -> None:
    page = (612.0, 792.0)  # US Letter in PDF points

    assert inside_page((72.0, 72.0, 540.0, 720.0), *page)
    assert inside_page((0.0, 0.0, 612.0, 792.0), *page)
    assert not inside_page((72.0, 72.0, 613.0, 720.0), *page)  # past right edge
    assert not inside_page((72.0, -1.0, 540.0, 720.0), *page)  # above top
    assert not inside_page((72.0, 72.0, 72.0, 720.0), *page)  # zero width


def test_cited_box_inside_the_element_overlaps_it() -> None:
    element = (0.0, 0.0, 1.0, 1.0)
    cell = (0.1, 0.2, 0.3, 0.4)

    assert overlaps_element(cell, element)


def test_cited_box_away_from_the_element_does_not_overlap() -> None:
    element = (0.0, 0.0, 0.4, 0.4)
    cell = (0.6, 0.6, 0.8, 0.8)

    assert not overlaps_element(cell, element)


def test_a_box_that_only_grazes_the_element_does_not_count() -> None:
    element = (0.0, 0.0, 0.5, 1.0)
    cell = (0.4, 0.0, 0.8, 1.0)  # 0.1 of 0.4 width is shared: 25%, below half

    assert not overlaps_element(cell, element)


def test_a_box_half_inside_the_element_counts() -> None:
    element = (0.0, 0.0, 0.5, 1.0)
    cell = (0.25, 0.0, 0.75, 1.0)  # half its width is inside

    assert overlaps_element(cell, element)


def test_a_box_with_no_area_never_overlaps() -> None:
    assert not overlaps_element((0.5, 0.5, 0.5, 0.5), (0.0, 0.0, 1.0, 1.0))
