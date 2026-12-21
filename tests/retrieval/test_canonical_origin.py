import pytest

from substantiate.domain.independence import lineage_key
from substantiate.retrieval.providers.base import canonical_origin


@pytest.mark.parametrize(
    "doi",
    [
        "10.48550/arXiv.2403.00001",
        "https://doi.org/10.48550/arXiv.2403.00001v2",
        "doi:10.48550/ARXIV.2403.00001",
    ],
)
def test_arxiv_doi_forms_become_the_arxiv_id(doi: str) -> None:
    assert canonical_origin(doi) == "arxiv:2403.00001"


def test_arxiv_doi_and_arxiv_url_then_share_a_lineage_key() -> None:
    assert lineage_key(canonical_origin("10.48550/arXiv.2403.00001")) == lineage_key(
        "https://arxiv.org/abs/2403.00001"
    )


def test_other_identifiers_are_unchanged() -> None:
    assert canonical_origin("10.1000/xyz") == "10.1000/xyz"
    assert canonical_origin("https://example.org/paper") == "https://example.org/paper"
    assert canonical_origin("arxiv:2403.00001") == "arxiv:2403.00001"
