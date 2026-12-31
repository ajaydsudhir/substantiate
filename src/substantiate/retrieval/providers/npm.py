"""npm registry: package search (name, version, description, publish date). Keyless.

Terms (docs.npmjs.com/policies/open-source-terms, checked 2026-12-31): third parties may
use the public APIs npm documents for public use, and may replicate registry data with
them. Licence information is provided by each package's publisher. npm publishes no
numeric rate limit: the terms forbid an unreasonable volume of requests and automated
access to the website (not to the API). Do not use npm security data beyond internal
use; this connector does not use it. Attribution is not required for registry data;
the record cites npm anyway.

This connector asks the search endpoint only. It returns the package name, version, and
description, and the record cites them. Licence fields are not in search results.
"""

from datetime import date, datetime
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json

SEARCH = "https://registry.npmjs.org/-/v1/search"
PAGE = "https://www.npmjs.com/package/"
INTERVAL_S = 1.0
MAX_RESULTS = 3
MAX_QUERY_CHARS = 200


class NpmProvider:
    name = "npm"

    def __init__(
        self, client: httpx.Client, *, limiter: IntervalLimiter | None = None
    ) -> None:
        self._client = client
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        term = " ".join(query.split())[:MAX_QUERY_CHARS]
        if not term:
            raise ValueError("query must not be blank")
        body = get_json(
            self._client,
            self._limiter,
            SEARCH,
            {"text": term, "size": MAX_RESULTS},
            label="npm",
        )
        found = (_package_result(obj) for obj in _objects(body))
        return [result for result in found if result is not None][:MAX_RESULTS]


def _objects(body: Any) -> list[dict[str, Any]]:
    if not isinstance(body, dict):
        raise ProviderError("npm response is not a JSON object")
    objects = body.get("objects")
    if not isinstance(objects, list):
        raise ProviderError("npm response has no objects list")
    return [obj for obj in objects if isinstance(obj, dict)]


def _package_result(obj: dict[str, Any]) -> SearchResult | None:
    package = obj.get("package")
    if not isinstance(package, dict) or not isinstance(package.get("name"), str):
        return None
    name = package["name"]
    version = package.get("version") if isinstance(package.get("version"), str) else ""
    description = (
        package.get("description")
        if isinstance(package.get("description"), str)
        else ""
    )
    published = _date(package.get("date"))
    url = f"{PAGE}{name}"
    stamp = published.isoformat() if published else "not given"
    text = (
        f"npm package {name} {version}: {description or 'no description'}. "
        f"Latest publish date {stamp}. Source: npm registry, {url}."
    )
    return SearchResult(
        provider=NpmProvider.name,
        title=f"npm: {name} {version}".strip(),
        url=url,
        origin=f"npm:{name}",
        source_type=SourceType.CODE_REPOSITORY,
        published_on=published,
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
