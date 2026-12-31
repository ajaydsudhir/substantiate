"""CourtListener (Free Law Project): US court opinions by search. Needs a token.

Terms (courtlistener.com/terms, the Terms of Service as last modified 2026-08-05, read
from the Free Law Project wiki copy and checked 2026-12-31): judicial opinions are
generally in the public domain. Rules that bind this connector: the token is personal
and must not be shared; the rate limits must be respected (default for a token: 5 a
minute, 50 an hour, 125 a day); attribute the source honestly and do not imply that
Free Law Project endorsed any analysis. Private research use is the only use checked
here; a public release needs its own review.

Limits in code: 12.5 seconds between calls (5 a minute), and at most 125 calls a day in
this process. The hourly cap is not enforced here. Several worker processes sharing one
token each keep their own count, so they can exceed the daily cap together: run one
search worker for CourtListener, or track the count in the database.

Fields come from the documented v4 search response (wiki.free.law/c/courtlistener/help/
api/rest/v4/search): caseName, citation (list), court, dateFiled, absolute_url, and the
snippet under opinions[]. The live shape is not yet checked: the endpoint answers 401
without a token. Run a live check with the owner's token before release.
"""

import re
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError

BASE = "https://www.courtlistener.com/api/rest/v4/search/"
SITE = "https://www.courtlistener.com"
INTERVAL_S = 12.5
DAILY_CAP = 125
MAX_RESULTS = 3
MAX_QUERY_CHARS = 200
MAX_SNIPPET_CHARS = 500
_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


class CourtListenerProvider:
    name = "courtlistener"

    def __init__(
        self,
        client: httpx.Client,
        *,
        token: str,
        limiter: IntervalLimiter | None = None,
        today: Callable[[], date] = date.today,
    ) -> None:
        if not token.strip():
            raise ValueError("a CourtListener token is required")
        self._client = client
        self._token = token.strip()
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)
        self._today = today
        self._day: date | None = None
        self._calls = 0

    def search(self, query: str) -> list[SearchResult]:
        term = _SPACE.sub(" ", query).strip()[:MAX_QUERY_CHARS]
        if not term:
            raise ValueError("query must not be blank")
        body = self._get(term)
        return [
            _opinion_result(row) for row in _rows(body)[:MAX_RESULTS] if _has_case(row)
        ]

    def _get(self, term: str) -> Any:
        self._spend_daily_call()
        self._limiter.wait()
        params = {"q": term, "type": "o", "page_size": MAX_RESULTS}
        headers = {"Authorization": f"Token {self._token}"}
        try:
            response = self._client.get(BASE, params=params, headers=headers)
        except httpx.HTTPError as error:
            # Name the failure only: the message would carry the request details.
            raise ProviderError(
                f"CourtListener request failed: {type(error).__name__}"
            ) from None
        if response.status_code >= 400:
            raise ProviderError(f"CourtListener returned HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError:
            raise ProviderError("CourtListener response is not JSON") from None

    def _spend_daily_call(self) -> None:
        today = self._today()
        if today != self._day:
            self._day, self._calls = today, 0
        if self._calls >= DAILY_CAP:
            raise ProviderError(
                f"CourtListener daily limit of {DAILY_CAP} calls reached in "
                "this process"
            )
        self._calls += 1


def _rows(body: Any) -> list[dict[str, Any]]:
    if not isinstance(body, dict):
        raise ProviderError("CourtListener response is not a JSON object")
    rows = body.get("results")
    if not isinstance(rows, list):
        raise ProviderError("CourtListener response has no results list")
    return [row for row in rows if isinstance(row, dict)]


def _has_case(row: dict[str, Any]) -> bool:
    return isinstance(row.get("caseName") or row.get("caseNameFull"), str)


def _snippet(row: dict[str, Any]) -> str:
    opinions = row.get("opinions")
    if not isinstance(opinions, list) or not opinions:
        return ""
    first = opinions[0]
    raw = first.get("snippet") if isinstance(first, dict) else None
    if not isinstance(raw, str):
        return ""
    plain = _SPACE.sub(" ", _TAG.sub(" ", raw)).strip()
    return plain[:MAX_SNIPPET_CHARS]


def _opinion_result(row: dict[str, Any]) -> SearchResult:
    case = str(row.get("caseName") or row.get("caseNameFull"))
    citations = row.get("citation")
    cited = (
        "; ".join(c for c in citations if isinstance(c, str))
        if isinstance(citations, list)
        else ""
    )
    court = str(row.get("court") or row.get("court_id") or "unknown court")
    filed = _date(row.get("dateFiled"))
    path = row.get("absolute_url")
    url = f"{SITE}{path}" if isinstance(path, str) and path.startswith("/") else SITE
    snippet = _snippet(row)
    cite_text = cited or "no reporter citation given"
    filed_text = filed.isoformat() if filed else "date not given"
    text = (
        f"US court opinion: {case}, {cite_text} ({court}, filed {filed_text}). "
        + (f"Excerpt: {snippet}. " if snippet else "")
        + f"Source: CourtListener (Free Law Project), {url}."
    )
    return SearchResult(
        provider=CourtListenerProvider.name,
        title=f"{case} ({cite_text})",
        url=url,
        origin=url,
        source_type=SourceType.OFFICIAL_DOCUMENTATION,
        published_on=filed,
        snippet=text[:500],
        record_text=text,
    )


def _date(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value[:10], "%Y-%m-%d").date()
    except ValueError:
        return None
