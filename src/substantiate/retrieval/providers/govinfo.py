"""GovInfo (GPO): US government publications by search. Needs an api.data.gov key.

Terms (govinfo.gov/features/api, the GPO API README, and the public-domain rule in
17 U.S.C. 105, checked 2026-12-31): an api.data.gov key is required (free signup at
govinfo.gov/api-signup). The GPO README gives 36,000 requests an hour. The README states
no licence and no attribution rule; the public-domain point comes from secondary sources
on 17 U.S.C. 105. Material by contractors or grantees, and third-party images, can be
under copyright. Cite GPO and govinfo as the source. Check the govinfo copyright notice
before public release.

Each record is one package: its title, package ID, granule ID when the hit is a part of
a package, its last-modified date, and the govinfo details link. The search returns
metadata, so the record cites the package, not its full text.

The key goes in the query string, as the GovInfo docs describe. Errors name the status
or the exception type only, so the key-bearing URL is never copied into an error.
"""

from datetime import date, datetime
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import normalise_key

SEARCH_URL = "https://api.govinfo.gov/search"
DETAILS = "https://www.govinfo.gov/app/details/"
INTERVAL_S = 0.5
MAX_RESULTS = 3
MAX_QUERY_CHARS = 200


class GovInfoProvider:
    name = "govinfo"

    def __init__(
        self,
        client: httpx.Client,
        *,
        api_key: str,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        key = normalise_key(api_key)
        if key is None:
            raise ValueError("a GovInfo API key is required")
        self._client = client
        self._key = key
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        term = " ".join(query.split())[:MAX_QUERY_CHARS]
        if not term:
            raise ValueError("query must not be blank")
        body = self._post(term)
        rows = body.get("results")
        if not isinstance(rows, list):
            raise ProviderError("GovInfo response has no results list")
        found = (_package_result(row) for row in rows if isinstance(row, dict))
        return [result for result in found if result is not None][:MAX_RESULTS]

    def _post(self, term: str) -> dict[str, Any]:
        self._limiter.wait()
        payload = {
            "query": term,
            "pageSize": str(MAX_RESULTS),
            "offsetMark": "*",
            "sorts": [{"field": "relevancy", "sortOrder": "DESC"}],
        }
        try:
            response = self._client.post(
                SEARCH_URL, params={"api_key": self._key}, json=payload
            )
        except httpx.HTTPError as error:
            raise ProviderError(
                f"GovInfo request failed: {type(error).__name__}"
            ) from None
        if response.status_code >= 400:
            raise ProviderError(f"GovInfo returned HTTP {response.status_code}")
        try:
            body = response.json()
        except ValueError:
            raise ProviderError("GovInfo response is not JSON") from None
        if not isinstance(body, dict):
            raise ProviderError("GovInfo response is not a JSON object")
        return body


def _text(row: dict[str, Any], key: str) -> str | None:
    value = row.get(key)
    return value if isinstance(value, str) and value else None


def _modified(value: str | None) -> date | None:
    if value is None:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _package_result(row: dict[str, Any]) -> SearchResult | None:
    title = _text(row, "title")
    package = _text(row, "packageId")
    if title is None or package is None:
        return None
    granule = _text(row, "granuleId")
    where = package if granule is None else f"{package}, {granule}"
    modified = _modified(_text(row, "lastModified"))
    stamp = modified.isoformat() if modified else "not given"
    url = f"{DETAILS}{package}"
    text = (
        f"GovInfo publication: {title} ({where}; last modified {stamp}). "
        f"Metadata record; full text at {url}. Source: GPO govinfo."
    )
    return SearchResult(
        provider=GovInfoProvider.name,
        title=title,
        url=url,
        origin=f"govinfo:{where}",
        source_type=SourceType.OFFICIAL_DOCUMENTATION,
        published_on=modified,
        snippet=text[:500],
        record_text=text,
    )
