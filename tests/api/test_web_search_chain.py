"""Web search selection (task 8.19): Tavily, then Brave, then Exa, then a gap.

Each provider gets the same per-run credit budget. Keys are fake values, used only to
construct the objects; nothing is sent.
"""

from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from substantiate.api.web_search import MissingSearchKey, select_web_search
from substantiate.retrieval.providers.brave import BraveProvider
from substantiate.retrieval.providers.exa import ExaProvider
from substantiate.retrieval.providers.tavily import TavilyProvider
from substantiate.settings import Settings

FAKE = SecretStr("fake-web-key-for-construction-only")


def _settings(**values: Any) -> Settings:
    return Settings(_env_file=None, **values)


def _pick(settings: Settings, tavily_key: str | None = None) -> object:
    """Mirror composition: keys come from settings, a blank one counts as unset."""
    return select_web_search(
        httpx.Client(),
        tavily_key=tavily_key,
        brave_key=_key(settings.brave_api_key),
        exa_key=_key(settings.exa_api_key),
        credit_cap=settings.tavily_credit_cap,
        search_cache=None,
    )


def _key(value: SecretStr | None) -> str | None:
    if value is None or not value.get_secret_value().strip():
        return None
    return value.get_secret_value()


def test_tavily_wins_when_its_key_is_set() -> None:
    # The caller resolves the Tavily key (request key, then .env) before this point.
    settings = _settings(brave_api_key=FAKE, exa_api_key=FAKE)
    search = _pick(settings, tavily_key="fake-tavily-key")
    assert isinstance(search, TavilyProvider)


def test_brave_is_used_when_tavily_is_absent() -> None:
    assert isinstance(
        _pick(_settings(brave_api_key=FAKE, exa_api_key=FAKE)), BraveProvider
    )


def test_exa_is_used_when_only_exa_is_set() -> None:
    assert isinstance(_pick(_settings(exa_api_key=FAKE)), ExaProvider)


def test_no_key_gives_the_missing_key_gap() -> None:
    assert isinstance(_pick(_settings()), MissingSearchKey)


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_brave_key_is_not_a_key(blank: str) -> None:
    search = _pick(_settings(brave_api_key=SecretStr(blank)))
    assert isinstance(search, MissingSearchKey)
