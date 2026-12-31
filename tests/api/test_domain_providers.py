from typing import Any

import httpx
from pydantic import SecretStr

from substantiate.api.composition import _domain_providers
from substantiate.settings import Settings
from substantiate.sources.descriptor import Domain


def _settings(**values: Any) -> Settings:
    return Settings(_env_file=None, **values)


def test_no_add_on_credential_means_no_domain_route() -> None:
    client = httpx.Client()

    assert _domain_providers(_settings(), client) == []
    assert _domain_providers(_settings(fred_api_key=SecretStr("  ")), client) == []


def test_each_credential_enables_its_finance_provider() -> None:
    client = httpx.Client()

    sec_only = _domain_providers(
        _settings(sec_user_agent="Lab lab@example.org"), client
    )
    both = _domain_providers(
        _settings(
            sec_user_agent="Lab lab@example.org",
            fred_api_key=SecretStr("fakekey0123456789abcdefghijklmn"),
        ),
        client,
    )

    assert [provider.name for _, provider in sec_only] == ["sec_edgar"]
    assert [provider.name for _, provider in both] == ["sec_edgar", "fred"]
    assert {domain for domain, _ in both} == {Domain.FINANCE}
