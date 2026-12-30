from datetime import date
from typing import Any

import pytest
from pydantic import ValidationError

from substantiate.domain.enums import Modality
from substantiate.sources.descriptor import Access, Domain, SourceDescriptor

CHECKED = date(2026, 12, 30)


def make(**overrides: object) -> SourceDescriptor:
    fields: dict[str, Any] = {
        "id": "arxiv",
        "name": "arXiv",
        "domain": Domain.SCHOLARLY,
        "modalities": frozenset({Modality.TEXT}),
        "access": Access.KEYLESS,
        "licence": "arXiv non-exclusive licence (per paper)",
        "terms_url": "https://info.arxiv.org/help/api/tou.html",
        "rate_limit_per_second": 1.0,
        "terms_checked": CHECKED,
    }
    fields.update(overrides)
    return SourceDescriptor(**fields)


def test_keyless_source_needs_no_credential_variable() -> None:
    source = make()
    assert source.credential_env is None
    assert source.access is Access.KEYLESS


def test_key_source_names_its_variable() -> None:
    source = make(
        id="fred",
        name="FRED",
        domain=Domain.FINANCE,
        access=Access.KEY,
        credential_env="FRED_API_KEY",
    )
    assert source.credential_env == "FRED_API_KEY"


def test_key_source_without_variable_is_rejected() -> None:
    with pytest.raises(ValidationError, match="credential_env"):
        make(access=Access.KEY, credential_env=None)


def test_keyless_source_with_variable_is_rejected() -> None:
    with pytest.raises(ValidationError, match="credential_env"):
        make(access=Access.KEYLESS, credential_env="SOME_VAR")


def test_identifier_source_names_its_contact_variable() -> None:
    source = make(
        id="sec_edgar",
        name="SEC EDGAR",
        domain=Domain.FINANCE,
        access=Access.IDENTIFIER,
        credential_env="SEC_USER_AGENT",
    )
    assert source.access is Access.IDENTIFIER


def test_optional_boost_key_is_allowed_on_keyless_source() -> None:
    source = make(
        id="pubmed",
        name="PubMed",
        domain=Domain.HEALTHCARE,
        boost_env="NCBI_API_KEY",
    )
    assert source.boost_env == "NCBI_API_KEY"
    assert source.access is Access.KEYLESS


@pytest.mark.parametrize("bad", ["", "ArXiv", "arxiv source", "-arxiv", "x" * 65])
def test_id_must_be_a_slug(bad: str) -> None:
    with pytest.raises(ValidationError):
        make(id=bad)


@pytest.mark.parametrize("bad", ["fred_api_key", "FRED-API-KEY", "1KEY"])
def test_variable_names_must_be_upper_snake(bad: str) -> None:
    with pytest.raises(ValidationError):
        make(access=Access.KEY, credential_env=bad)


@pytest.mark.parametrize(
    "url", ["http://example.org/terms", "ftp://example.org", "example.org/terms"]
)
def test_terms_url_must_be_https(url: str) -> None:
    with pytest.raises(ValidationError):
        make(terms_url=url)


@pytest.mark.parametrize("rate", [0, -1.0])
def test_rate_limit_must_be_positive(rate: float) -> None:
    with pytest.raises(ValidationError):
        make(rate_limit_per_second=rate)


def test_modalities_must_not_be_empty() -> None:
    with pytest.raises(ValidationError):
        make(modalities=frozenset())


def test_licence_must_be_stated() -> None:
    with pytest.raises(ValidationError):
        make(licence="  ")


def test_descriptor_is_immutable() -> None:
    source = make()
    with pytest.raises(ValidationError):
        source.name = "changed"  # ty: ignore[invalid-assignment]


def test_unknown_field_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make(price_usd=0.0)
