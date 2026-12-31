"""PyPI: package metadata (version, summary, licence) for a package named in a query.

Terms (policies.python.org PyPI Terms of Service and Acceptable Use Policy, checked
2026-12-31 from the pasted copy): use of the API is allowed; scraping the website is not
(the policy says collection through the API is not scraping). The policy bars excessive
automated bulk activity, and says PyPI is primarily for installing and running code, not
for research. This connector makes a few lookups per query, so it is well inside the
policy, but the purpose note means private research use only until reviewed. No API key
and no published numeric limit; this connector paces to one request a second.

The connector runs only when the query names Python packages (words such as python,
pip, package, or library). A package is then named by the query's words: each word that
fits the PyPI name pattern is looked up, at most MAX_NAMES. Any word that matches an
existing package is cited, so a word that is only a common English word can return an
unrelated package: the record shows the package name for review. A missing package
(404) is skipped, not an error.
"""

import re
from typing import Any
from urllib.parse import quote

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError

BASE = "https://pypi.org/pypi"
PAGE = "https://pypi.org/project/"
INTERVAL_S = 1.0
MAX_NAMES = 2
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9._-]{2,}")
_TRIGGER = re.compile(
    r"\b(python|pypi|pip|package|packages|library|module)\b", re.IGNORECASE
)


def candidate_names(query: str) -> list[str]:
    """Lowercase words of 3+ characters that fit the PyPI name pattern, capped."""
    names: list[str] = []
    for word in _NAME.findall(query):
        lowered = word.lower()
        if _TRIGGER.fullmatch(word) or lowered in names:
            continue
        names.append(lowered)
    return names[:MAX_NAMES]


class PyPIProvider:
    name = "pypi"

    def __init__(
        self, client: httpx.Client, *, limiter: IntervalLimiter | None = None
    ) -> None:
        self._client = client
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        if not query.strip():
            raise ValueError("query must not be blank")
        if not _TRIGGER.search(query):
            return []
        results: list[SearchResult] = []
        for name in candidate_names(query):
            body = self._project(name)
            result = None if body is None else _project_result(body)
            if result is not None:
                results.append(result)
        return results

    def _project(self, name: str) -> dict[str, Any] | None:
        self._limiter.wait()
        try:
            response = self._client.get(f"{BASE}/{quote(name, safe='')}/json")
        except httpx.HTTPError as error:
            raise ProviderError(
                f"PyPI request failed: {type(error).__name__}"
            ) from None
        if response.status_code == 404:
            return None
        if response.status_code >= 400:
            raise ProviderError(f"PyPI returned HTTP {response.status_code}")
        try:
            body = response.json()
        except ValueError:
            raise ProviderError("PyPI response is not JSON") from None
        if not isinstance(body, dict) or not isinstance(body.get("info"), dict):
            raise ProviderError("PyPI response has no info object")
        return body


def _text(info: dict[str, Any], key: str) -> str:
    value = info.get(key)
    return value.strip() if isinstance(value, str) else ""


def _project_result(body: dict[str, Any]) -> SearchResult | None:
    info = body["info"]
    name = _text(info, "name")
    if not name:
        return None
    version = _text(info, "version")
    summary = _text(info, "summary") or "no summary"
    licence = _text(info, "license") or "not stated in metadata"
    url = f"{PAGE}{name}/"
    text = (
        f"PyPI package {name} {version}: {summary}. Licence in metadata: {licence}. "
        f"Source: PyPI, {url}."
    )
    return SearchResult(
        provider=PyPIProvider.name,
        title=f"PyPI: {name} {version}".strip(),
        url=url,
        origin=f"pypi:{name}",
        source_type=SourceType.CODE_REPOSITORY,
        published_on=None,
        snippet=text[:500],
        record_text=text,
    )
