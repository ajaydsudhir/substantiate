"""Kaggle datasets: dataset listings with licence name. Keyed (username and key).

Auth: HTTP Basic with the Kaggle username and API key, sent as a header only. The key
never enters the URL, so the replay cache cannot store it.

Terms: each Kaggle dataset has its own licence name, which is shown in the record. The
Kaggle terms of use were NOT VERIFIED by reading the page here. Licence to be verified
by the owner before public use. Endpoint shape: documented list endpoint; NOT LIVE-
TESTED (no credentials in this environment).

Search runs only when the query names a dataset.
"""

import base64
import re
from datetime import date
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json

API = "https://www.kaggle.com/api/v1/datasets/list"
INTERVAL_S = 1.0
MAX_RESULTS = 3
_TRIGGER = re.compile(r"\b(datasets?|kaggle)\b", re.IGNORECASE)


class KaggleProvider:
    name = "kaggle"

    def __init__(
        self,
        client: httpx.Client,
        *,
        username: str,
        key: str,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        if not username.strip() or not key.strip():
            raise ValueError("Kaggle needs both a username and a key")
        self._client = client
        token = base64.b64encode(f"{username}:{key}".encode()).decode()
        self._headers = {"Authorization": f"Basic {token}"}
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        if not _TRIGGER.search(query):
            return []
        body = get_json(
            self._client,
            self._limiter,
            API,
            {"search": query, "pageSize": MAX_RESULTS},
            label="Kaggle",
            headers=self._headers,
        )
        if not isinstance(body, list):
            raise ProviderError("Kaggle response is not a list")
        return [_record(d) for d in body if isinstance(d, dict) and "ref" in d]


def _record(dataset: dict[str, Any]) -> SearchResult:
    ref = str(dataset["ref"])
    title = str(dataset.get("title") or ref)
    url = f"https://www.kaggle.com/datasets/{ref}"
    licence = dataset.get("licenseName") or "not stated on the listing"
    text = (
        f"Kaggle dataset {ref}: {title}. {str(dataset.get('subtitle') or '')[:200]} "
        f"Owner: {dataset.get('ownerName') or 'not stated'}. "
        f"Licence: {licence}. Downloads {dataset.get('downloadCount', '?')}. "
        f"Source: {url}. Licence per dataset; Kaggle terms not verified."
    )
    return SearchResult(
        provider=KaggleProvider.name,
        title=title,
        url=url,
        origin=f"kaggle:{ref}",
        source_type=SourceType.OTHER,
        published_on=_day(str(dataset.get("lastUpdated") or "")),
        snippet=text[:500],
        record_text=text,
    )


def _day(value: str) -> date | None:
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None
