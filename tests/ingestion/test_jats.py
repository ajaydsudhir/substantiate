"""JATS full text (task 8.5): body paragraphs with section paths, open-access check."""

from pathlib import Path

import pytest

from substantiate.domain.enums import Modality
from substantiate.ingestion.jats import is_open_access, parse_jats
from substantiate.ingestion.parsers.base import ParseError

FIXTURE = Path(__file__).parent.parent / "retrieval" / "fixtures" / "pubmed"


def test_body_paragraphs_keep_their_section_path() -> None:
    elements = parse_jats((FIXTURE / "pmc_PMC10238539.xml").read_bytes())

    assert len(elements) == 50
    assert all(element.modality is Modality.TEXT for element in elements)
    assert elements[0].section == "Introduction"
    sections = {element.section for element in elements}
    assert "Material and methods > Dataset" in sections


def test_figures_tables_and_references_are_not_body_text() -> None:
    elements = parse_jats((FIXTURE / "pmc_PMC10238539.xml").read_bytes())

    assert not any(element.text.startswith("Fig.") for element in elements)
    assert all(element.text.strip() for element in elements)


def test_open_access_is_read_from_the_licence_statement() -> None:
    assert is_open_access((FIXTURE / "pmc_PMC10238539.xml").read_bytes()) is True


def test_article_without_licence_is_not_open_access() -> None:
    data = b"<article><front><article-meta/></front><body><p>x</p></body></article>"

    assert is_open_access(data) is False


def test_malformed_xml_is_a_parse_error() -> None:
    with pytest.raises(ParseError):
        parse_jats(b"<article><body>")


def test_article_without_body_is_a_parse_error() -> None:
    with pytest.raises(ParseError):
        parse_jats(b"<article><front/></article>")
