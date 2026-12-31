"""crates.io: Rust crate search (name, newest version, description, date). Keyless.

Terms (crates.io/policies and crates.io/data-access, checked 2026-12-31): the sparse
index and static CDN have no rate limit. The crates.io API asks for at most 1 request
per second and a User-Agent that identifies the application. This connector uses the
API search, so it keeps to 1 request per second and sends a generic User-Agent with a
contact address that the operator sets. Usage policy forbids bulk automated activity;
one search per question is within that.

Search runs only when the query names Rust or crates, so unrelated code questions do
not return crates. Licence fields are not in search results and are not cited.
"""

import re
from datetime import date, datetime
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json

SEARCH = "https://crates.io/api/v1/crates"
PAGE = "https://crates.io/crates/"
INTERVAL_S = 1.0
MAX_RESULTS = 3
MAX_QUERY_CHARS = 200
USER_AGENT = "Substantiate-Research substantiate-verify@example.invalid"
_TRIGGER = re.compile(r"\b(rust|rustlang|crate|crates|cargo)\b", re.IGNORECASE)


class CratesProvider:
    name = "crates"

    def __init__(
        self, client: httpx.Client, *, limiter: IntervalLimiter | None = None
    ) -> None:
        self._client = client
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        if not _TRIGGER.search(query):
            return []
        term = " ".join(_TRIGGER.sub(" ", query).split())[:MAX_QUERY_CHARS]
        if not term:
            return []
        body = get_json(
            self._client,
            self._limiter,
            SEARCH,
            {"q": term, "per_page": MAX_RESULTS},
            label="crates.io",
            headers={"User-Agent": USER_AGENT},
        )
        found = (_crate_result(obj) for obj in _crates(body))
        return [result for result in found if result is not None][:MAX_RESULTS]


def _crates(body: Any) -> list[dict[str, Any]]:
    if not isinstance(body, dict):
        raise ProviderError("crates.io response is not a JSON object")
    crates = body.get("crates")
    if not isinstance(crates, list):
        raise ProviderError("crates.io response has no crates list")
    return [crate for crate in crates if isinstance(crate, dict)]


def _crate_result(crate: dict[str, Any]) -> SearchResult | None:
    name = crate.get("name")
    if not isinstance(name, str) or not name:
        return None
    version = crate.get("newest_version")
    version = version if isinstance(version, str) else ""
    description = crate.get("description")
    description = description if isinstance(description, str) else ""
    updated = _date(crate.get("updated_at"))
    url = f"{PAGE}{name}"
    stamp = updated.isoformat() if updated else "not given"
    text = (
        f"Rust crate {name} {version}: {description or 'no description'}. "
        f"Last updated {stamp}. Source: crates.io, {url}."
    )
    return SearchResult(
        provider=CratesProvider.name,
        title=f"crates.io: {name} {version}".strip(),
        url=url,
        origin=f"crates:{name}",
        source_type=SourceType.CODE_REPOSITORY,
        published_on=updated,
        snippet=text[:500],
        record_text=text,
    )


def _date(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None
