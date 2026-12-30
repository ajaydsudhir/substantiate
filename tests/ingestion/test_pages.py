from collections.abc import Callable

import pytest

from substantiate.domain.enums import Modality
from substantiate.ingestion.elements import Element
from substantiate.ingestion.pages import route_pages


def text_on(page: int) -> Element:
    return Element("some text", Modality.TEXT, page=page)


def test_pages_with_elements_are_text_and_the_rest_are_image_only() -> None:
    route = route_pages(4, [text_on(1), text_on(3)])

    assert route.text_pages == (1, 3)
    assert route.image_only_pages == (2, 4)


def test_element_without_page_does_not_make_a_page_text() -> None:
    route = route_pages(2, [Element("html text", Modality.TEXT)])

    assert route.text_pages == ()
    assert route.image_only_pages == (1, 2)


def test_zero_pages_gives_empty_routes() -> None:
    assert route_pages(0, []).text_pages == ()
    assert route_pages(0, []).image_only_pages == ()


def test_negative_page_count_is_refused() -> None:
    with pytest.raises(ValueError):
        route_pages(-1, [])


def test_image_only_page_from_a_real_pdf_is_routed_to_images(
    make_pdf: Callable[[list[list[str]]], bytes],
) -> None:
    pytest.importorskip("docling", reason="needs the ml dependency group")
    from substantiate.ingestion.parsers.pdf import convert_pdf, text_elements

    body = make_pdf([["Revenue grew by 12 percent."], []])
    document = convert_pdf(body)

    route = route_pages(document.num_pages(), text_elements(document))

    assert route.text_pages == (1,)
    assert route.image_only_pages == (2,)
