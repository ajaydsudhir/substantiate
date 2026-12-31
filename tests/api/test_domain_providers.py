from typing import Any

import httpx
from pydantic import SecretStr

from substantiate.api.composition import _domain_providers
from substantiate.retrieval.interfaces import SearchProvider
from substantiate.settings import Settings
from substantiate.sources.descriptor import Domain

KEYLESS = [
    "world_bank",
    "ecb",
    "eurostat",
    "openfda",
    "rxnav",
    "medlineplus",
    "who_gho",
    "ecfr",
    "eurlex",
    "npm",
    "pypi",
    "crates",
    "usgs_quakes",
    "eric",
    "urban_education",
    "openstax",
    "mlb_stats",
    "bls",
    "hf_datasets",
    "zenodo",
    "gdelt",
    "wikipedia",
    "wikidata",
    "stackexchange",
]
MARKET = ["alpha_vantage", "polygon", "fmp"]
KEY = SecretStr("fakekey0123456789abcdefghijklmn")  # not a real key; fixtures only


def _settings(**values: Any) -> Settings:
    return Settings(_env_file=None, **values)


def _names(providers: list[tuple[Domain, SearchProvider]]) -> list[str]:
    return [provider.name for _, provider in providers]


def _domains(providers: list[tuple[Domain, SearchProvider]]) -> dict[str, Domain]:
    return {provider.name: domain for domain, provider in providers}


def test_keyless_statistics_are_always_on() -> None:
    providers = _domain_providers(_settings(), httpx.Client())

    assert _names(providers) == KEYLESS
    domains = _domains(providers)
    assert domains["world_bank"] is Domain.GOVERNMENT
    assert domains["ecb"] is Domain.FINANCE
    assert domains["eurostat"] is Domain.GOVERNMENT
    assert domains["openfda"] is Domain.HEALTHCARE
    assert domains["rxnav"] is Domain.HEALTHCARE
    assert domains["medlineplus"] is Domain.HEALTHCARE
    assert domains["who_gho"] is Domain.GOVERNMENT
    assert domains["ecfr"] is Domain.LAW
    assert domains["eurlex"] is Domain.LAW
    assert domains["npm"] is Domain.CODE
    assert domains["pypi"] is Domain.CODE
    assert domains["crates"] is Domain.CODE
    assert domains["eric"] is Domain.EDUCATION
    assert domains["urban_education"] is Domain.EDUCATION
    assert domains["openstax"] is Domain.EDUCATION
    assert domains["mlb_stats"] is Domain.SPORTS
    assert domains["usgs_quakes"] is Domain.ENVIRONMENT
    assert domains["bls"] is Domain.GOVERNMENT


def test_blank_credentials_add_no_keyed_provider() -> None:
    providers = _domain_providers(
        _settings(fred_api_key=SecretStr("  ")), httpx.Client()
    )

    assert _names(providers) == KEYLESS


def test_each_credential_enables_its_provider() -> None:
    client = httpx.Client()

    sec_only = _domain_providers(
        _settings(sec_user_agent="Lab lab@example.org"), client
    )
    both = _domain_providers(
        _settings(sec_user_agent="Lab lab@example.org", fred_api_key=KEY), client
    )

    assert _names(sec_only) == [*KEYLESS, "sec_edgar"]
    assert _names(both) == [*KEYLESS, "sec_edgar", "fred"]
    assert _domains(both)["fred"] is Domain.FINANCE
    assert _domains(both)["sec_edgar"] is Domain.FINANCE


def test_each_market_key_enables_its_finance_provider() -> None:
    enabled = _domain_providers(
        _settings(alpha_vantage_api_key=KEY, polygon_api_key=KEY, fmp_api_key=KEY),
        httpx.Client(),
    )

    assert _names(enabled) == [*KEYLESS, *MARKET]
    domains = _domains(enabled)
    assert {domains[name] for name in MARKET} == {Domain.FINANCE}


def test_blank_market_key_adds_no_market_provider() -> None:
    blank = SecretStr("   ")

    providers = _domain_providers(
        _settings(
            alpha_vantage_api_key=blank, polygon_api_key=blank, fmp_api_key=blank
        ),
        httpx.Client(),
    )

    assert _names(providers) == KEYLESS


def test_courtlistener_token_enables_law_provider_only_when_set() -> None:
    client = httpx.Client()
    without = _domain_providers(_settings(), client)
    blank = _domain_providers(_settings(courtlistener_token=SecretStr("  ")), client)
    with_token = _domain_providers(_settings(courtlistener_token=KEY), client)

    assert "courtlistener" not in _names(without)
    assert "courtlistener" not in _names(blank)
    assert _names(with_token) == [*KEYLESS, "courtlistener"]
    assert _domains(with_token)["courtlistener"] is Domain.LAW


def test_govinfo_key_enables_law_provider_only_when_set() -> None:
    client = httpx.Client()
    without = _domain_providers(_settings(), client)
    blank = _domain_providers(_settings(govinfo_api_key=SecretStr(" ")), client)
    with_key = _domain_providers(_settings(govinfo_api_key=KEY), client)

    assert "govinfo" not in _names(without)
    assert "govinfo" not in _names(blank)
    assert _names(with_key) == [*KEYLESS, "govinfo"]
    assert _domains(with_key)["govinfo"] is Domain.LAW


def test_patent_providers_need_their_credentials() -> None:
    client = httpx.Client()
    none = _names(_domain_providers(_settings(), client))
    assert "epo_ops" not in none and "patentsview" not in none
    only_key = _names(_domain_providers(_settings(epo_consumer_key=KEY), client))
    assert "epo_ops" not in only_key  # EPO needs the secret as well
    both = _names(
        _domain_providers(
            _settings(epo_consumer_key=KEY, epo_consumer_secret=KEY), client
        )
    )
    assert "epo_ops" in both
    pv = _names(_domain_providers(_settings(patentsview_api_key=KEY), client))
    assert "patentsview" in pv


def test_kaggle_needs_username_and_key() -> None:
    client = httpx.Client()
    key_only = _domain_providers(_settings(kaggle_key=KEY), client)
    both = _domain_providers(_settings(kaggle_key=KEY, kaggle_username="ada"), client)
    assert "kaggle" not in _names(key_only)
    assert "kaggle" in _names(both)


def test_nominatim_needs_a_contact_identifier() -> None:
    client = httpx.Client()
    blank = _domain_providers(_settings(nominatim_contact="  "), client)
    with_contact = _domain_providers(
        _settings(nominatim_contact="ops@example.invalid"), client
    )
    assert "nominatim" not in _names(blank)
    assert "nominatim" in _names(with_contact)
