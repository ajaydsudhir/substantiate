from datetime import date
from typing import Any

import pytest
from pydantic import SecretStr

from substantiate.domain.enums import Modality
from substantiate.settings import Settings
from substantiate.sources.descriptor import Access, Domain, SourceDescriptor
from substantiate.sources.registry import configured_variables, decide

CHECKED = date(2026, 12, 30)


def source(
    id: str,
    access: Access = Access.KEYLESS,
    credential_env: str | None = None,
    boost_env: str | None = None,
) -> SourceDescriptor:
    return SourceDescriptor(
        id=id,
        name=id,
        domain=Domain.SCHOLARLY,
        modalities=frozenset({Modality.TEXT}),
        access=access,
        credential_env=credential_env,
        boost_env=boost_env,
        licence="test licence",
        terms_url="https://example.org/terms",
        rate_limit_per_second=1.0,
        terms_checked=CHECKED,
    )


def test_keyless_source_is_enabled_with_no_configuration() -> None:
    (decision,) = decide([source("arxiv")], frozenset())
    assert decision.enabled
    assert decision.reason == "keyless: always on"


def test_key_source_is_disabled_without_its_variable() -> None:
    fred = source("fred", Access.KEY, "FRED_API_KEY")
    (decision,) = decide([fred], frozenset())
    assert not decision.enabled
    assert decision.reason == "missing FRED_API_KEY"


def test_key_source_is_enabled_with_its_variable() -> None:
    fred = source("fred", Access.KEY, "FRED_API_KEY")
    (decision,) = decide([fred], frozenset({"FRED_API_KEY"}))
    assert decision.enabled
    assert decision.reason == "FRED_API_KEY set"


def test_identifier_source_needs_its_contact_variable() -> None:
    sec = source("sec_edgar", Access.IDENTIFIER, "SEC_USER_AGENT")
    (off,) = decide([sec], frozenset())
    (on,) = decide([sec], frozenset({"SEC_USER_AGENT"}))
    assert not off.enabled
    assert on.enabled


def test_boost_key_does_not_change_enablement() -> None:
    pubmed = source("pubmed", boost_env="NCBI_API_KEY")
    (without,) = decide([pubmed], frozenset())
    (with_key,) = decide([pubmed], frozenset({"NCBI_API_KEY"}))
    assert without.enabled and with_key.enabled
    assert not without.boosted
    assert with_key.boosted


def test_keys_for_other_sources_do_not_enable_a_source() -> None:
    fred = source("fred", Access.KEY, "FRED_API_KEY")
    (decision,) = decide([fred], frozenset({"CENSUS_API_KEY"}))
    assert not decision.enabled


def test_decisions_keep_input_order() -> None:
    sources = [source("b"), source("a", Access.KEY, "A_KEY"), source("c")]
    ids = [d.source.id for d in decide(sources, frozenset())]
    assert ids == ["b", "a", "c"]


def test_duplicate_source_ids_are_rejected() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        decide([source("arxiv"), source("arxiv")], frozenset())


@pytest.fixture(autouse=True)
def no_provider_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings also read the process environment; start every test from none."""
    for field in Settings.model_fields:
        monkeypatch.delenv(field.upper(), raising=False)


def settings_with(**values: Any) -> Settings:
    return Settings(_env_file=None, database_url="postgresql://x", **values)


def test_configured_variables_lists_only_nonblank_values() -> None:
    cfg = settings_with(
        fred_api_key=SecretStr("abc"),
        census_api_key=SecretStr(""),
        ncbi_api_key=SecretStr("   "),
        sec_user_agent="Name name@example.org",
        unpaywall_email="",
    )
    names = configured_variables(cfg)
    assert "FRED_API_KEY" in names
    assert "SEC_USER_AGENT" in names
    assert "CENSUS_API_KEY" not in names
    assert "NCBI_API_KEY" not in names
    assert "UNPAYWALL_EMAIL" not in names


def test_configured_variables_empty_by_default() -> None:
    names = configured_variables(settings_with())
    assert "TAVILY_API_KEY" not in names
    assert "FRED_API_KEY" not in names
