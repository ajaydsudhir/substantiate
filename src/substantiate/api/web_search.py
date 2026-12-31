"""Choose the web search provider for a run: Tavily, then Brave, then Exa (task 8.19).

Kept out of composition.py so the choice can be tested without building the whole
worker graph. Each provider charges the same per-run credit budget. With no key, the
search reports a gap on every call.
"""

import httpx

from substantiate.llm.durable import CallStore
from substantiate.retrieval.durable import DurableSearch, TextAndImageSearch
from substantiate.retrieval.interfaces import SearchResult, WebImage
from substantiate.retrieval.providers.base import CreditCap, ProviderError
from substantiate.retrieval.providers.brave import BraveProvider
from substantiate.retrieval.providers.exa import ExaProvider
from substantiate.retrieval.providers.tavily import TavilyProvider


class MissingSearchKey:
    """Stands in for the web search when no key is set. Each search reports a gap."""

    name = "web_search"

    def search(self, query: str) -> list[SearchResult]:
        raise ProviderError("no web search key is set (TAVILY, BRAVE or EXA)")

    def search_images(self, query: str) -> list[WebImage]:
        raise ProviderError("no web search key is set (TAVILY, BRAVE or EXA)")


def select_web_search(
    http: httpx.Client,
    *,
    tavily_key: str | None,
    brave_key: str | None,
    exa_key: str | None,
    credit_cap: float,
    search_cache: CallStore | None,
) -> TextAndImageSearch:
    """Return the first provider whose key is set, wrapped in the durable cache.

    The caller resolves each key (request key first, then .env). A blank key counts as
    unset, so the caller passes None for it.
    """
    search: TextAndImageSearch
    if tavily_key is not None:
        search = TavilyProvider(http, api_key=tavily_key, cap=CreditCap(credit_cap))
    elif brave_key is not None:
        search = BraveProvider(http, api_key=brave_key, cap=CreditCap(credit_cap))
    elif exa_key is not None:
        search = ExaProvider(http, api_key=exa_key, cap=CreditCap(credit_cap))
    else:
        return MissingSearchKey()
    if search_cache is not None:
        # A re-run reads finished searches from here: no second credit (7.4).
        search = DurableSearch(search, search_cache)
    return search
