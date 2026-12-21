from substantiate.domain.independence import lineage_key
from substantiate.ingestion.lineage import identifiers_in, raw_document_hash


def test_doi_in_text_gives_the_domain_lineage_key() -> None:
    text = "Published as https://doi.org/10.1000/XYZ123 in 2024."

    assert identifiers_in(text) == [lineage_key("doi:10.1000/xyz123")]


def test_trailing_full_stop_is_not_part_of_the_doi() -> None:
    assert identifiers_in("See doi:10.1000/abc.") == [lineage_key("10.1000/abc")]


def test_arxiv_id_with_version_is_normalised() -> None:
    text = "Preprint arXiv:2401.12345v3 describes the method."

    assert identifiers_in(text) == ["arxiv:2401.12345"]


def test_repeated_identifier_is_listed_once() -> None:
    text = "arXiv:2401.12345 in the abstract, arXiv:2401.12345v2 in the appendix"

    assert identifiers_in(text) == ["arxiv:2401.12345"]


def test_doi_and_arxiv_forms_are_not_merged_without_an_alias() -> None:
    # The domain does not infer that these are one paper (ADR 0011).
    text = "arXiv:2401.12345 and doi:10.48550/arXiv.2401.12345"

    keys = identifiers_in(text)

    assert "arxiv:2401.12345" in keys
    assert len(keys) == 2


def test_text_without_identifiers_gives_nothing() -> None:
    assert identifiers_in("No references here, only prose.") == []


def test_raw_hash_is_sha256_of_bytes() -> None:
    assert raw_document_hash(b"abc") == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )


def test_raw_hash_changes_with_one_byte() -> None:
    assert raw_document_hash(b"abc") != raw_document_hash(b"abd")
