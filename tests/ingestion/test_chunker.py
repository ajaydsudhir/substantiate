import pytest

from substantiate.domain.enums import Modality
from substantiate.ingestion.chunker import FALLBACK_SECTION, chunk
from substantiate.ingestion.elements import Element


def test_short_element_is_one_unit_with_its_location() -> None:
    units = chunk([Element("Short.", Modality.TEXT, section="Intro", page=2)])

    assert len(units) == 1
    assert units[0].text == "Short."
    assert units[0].page == 2
    assert units[0].section == "Intro"
    assert units[0].element_index == 0


def test_long_paragraph_splits_at_sentences_without_losing_words() -> None:
    sentence = "The model scored well on the held-out split. "
    text = sentence * 40
    units = chunk([Element(text, Modality.TEXT, section="Results")], max_chars=200)

    assert all(len(u.text) <= 200 for u in units)
    assert len(units) > 1
    assert " ".join(u.text for u in units).split() == text.split()


def test_one_word_longer_than_the_limit_is_hard_split() -> None:
    word = "x" * 50
    units = chunk([Element(word, Modality.TEXT, section="S")], max_chars=10)

    assert all(len(u.text) <= 10 for u in units)
    assert "".join(u.text for u in units) == word


def test_table_keeps_one_row_per_line() -> None:
    table = "Model | Score\nAlpha | 0.71\nBeta | 0.64"
    units = chunk([Element(table, Modality.TABLE, section="T", page=1)], max_chars=20)

    rows = [line for u in units for line in u.text.split("\n")]
    assert rows == ["Model | Score", "Alpha | 0.71", "Beta | 0.64"]


def test_code_keeps_indentation() -> None:
    code = "def f():\n    return 1"
    units = chunk([Element(code, Modality.CODE, section="Code")])

    assert units[0].text == "def f():\n    return 1"


def test_every_unit_has_a_page_or_a_section() -> None:
    elements = [
        Element("With page only.", Modality.TEXT, page=3),
        Element("With section only.", Modality.TEXT, section="Methods"),
        Element("With neither.", Modality.TEXT),
    ]

    units = chunk(elements)

    assert all(u.page is not None or u.section for u in units)
    assert units[2].section == FALLBACK_SECTION


def test_empty_and_blank_elements_give_no_units() -> None:
    units = chunk(
        [Element("   ", Modality.TEXT, section="S"), Element("", Modality.TEXT)]
    )

    assert units == []


def test_units_point_back_to_their_source_element() -> None:
    elements = [
        Element("First.", Modality.TEXT, section="A"),
        Element("Second.", Modality.TEXT, section="B"),
    ]

    units = chunk(elements)

    assert [u.element_index for u in units] == [0, 1]


def test_zero_limit_is_refused() -> None:
    with pytest.raises(ValueError):
        chunk([Element("text", Modality.TEXT, section="S")], max_chars=0)
