"""Stack Exchange API 2.3: Stack Overflow question search. Keyless; a key is optional.

Quota: 300 requests per day per IP without a key. A registered app key raises the daily
quota (the exact figure is on StackApps; NOT VERIFIED here). The response carries
`quota_remaining`; the key goes in the query string, as the API requires, so it is never
logged here: errors name the error_id only.

Terms: content is CC BY-SA with attribution. The 2024 data-dump licence change (dump
downloads limited to own use) and the API terms were NOT VERIFIED: the Stack Exchange
pages could not be read here. Licence to be verified by the owner before public use.

Domain-gated only (CODE route); no keyword trigger.
"""

from datetime import UTC, date, datetime
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json

API = "https://api.stackexchange.com/2.3/search/advanced"
INTERVAL_S = 1.0
MAX_RESULTS = 3
SITE = "stackoverflow"


class StackExchangeProvider:
    name = "stackexchange"

    def __init__(
        self,
        client: httpx.Client,
        *,
        key: str | None = None,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        self._client = client
        self._key = key
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        params: dict[str, Any] = {
            "q": query,
            "site": SITE,
            "pagesize": MAX_RESULTS,
            "order": "desc",
            "sort": "relevance",
        }
        if self._key:
            params["key"] = self._key
        body = get_json(
            self._client, self._limiter, API, params, label="Stack Exchange"
        )
        if not isinstance(body, dict):
            raise ProviderError("Stack Exchange response is not an object")
        if "error_id" in body:
            # error_message is not quoted: it can echo request parameters.
            raise ProviderError(f"Stack Exchange error {body['error_id']}")
        items = body.get("items")
        if not isinstance(items, list):
            raise ProviderError("Stack Exchange response has no items list")
        return [_question(i) for i in items if isinstance(i, dict) and "link" in i]


def _question(item: dict[str, Any]) -> SearchResult:
    title = str(item.get("title") or item["link"])
    tags = ", ".join(str(t) for t in item.get("tags", [])[:5]) or "none"
    text = (
        f"Stack Overflow question: {title}. Score {item.get('score', '?')}, "
        f"{item.get('answer_count', '?')} answers, "
        f"{'accepted answer' if item.get('is_answered') else 'no accepted answer'}. "
        f"Tags: {tags}. Source: {item['link']}. "
        "Content CC BY-SA with attribution (licence to be verified)."
    )
    return SearchResult(
        provider=StackExchangeProvider.name,
        title=title,
        url=str(item["link"]),
        origin=f"stackoverflow:{item.get('question_id', item['link'])}",
        source_type=SourceType.FORUM_POST,
        published_on=_created(item.get("creation_date")),
        snippet=text[:500],
        record_text=text,
    )


def _created(value: Any) -> date | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return datetime.fromtimestamp(value, tz=UTC).date()
