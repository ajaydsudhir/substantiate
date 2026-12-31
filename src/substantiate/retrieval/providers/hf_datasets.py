"""Hugging Face datasets: dataset cards and sample rows. Keyless; a token is optional.

Terms: the Hugging Face terms of service were NOT VERIFIED by reading the page here.
Each dataset carries its own licence in its `license:` tag. That tag is shown in every
card record. Licence to be verified by the owner before public use.

Search runs only when the query names datasets. The top card gets sample rows from the
datasets server. A failure there is tolerated: the cards are still returned.
"""

import json
import re
from datetime import date
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json

SEARCH_API = "https://huggingface.co/api/datasets"
ROWS_API = "https://datasets-server.huggingface.co"
INTERVAL_S = 1.0
MAX_DATASETS = 3
SAMPLE_ROWS = 2
_TRIGGER = re.compile(r"\b(datasets?|corpus|corpora|benchmark)\b", re.IGNORECASE)


class HuggingFaceProvider:
    name = "hf_datasets"

    def __init__(
        self,
        client: httpx.Client,
        *,
        token: str | None = None,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        self._client = client
        self._headers = {"Authorization": f"Bearer {token}"} if token else None
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        if not _TRIGGER.search(query):
            return []
        cards = get_json(
            self._client,
            self._limiter,
            SEARCH_API,
            {"search": query, "limit": MAX_DATASETS},
            label="Hugging Face",
            headers=self._headers,
        )
        if not isinstance(cards, list):
            raise ProviderError("Hugging Face response is not a list")
        valid = [
            c for c in cards if isinstance(c, dict) and isinstance(c.get("id"), str)
        ]
        results = [_card(c) for c in valid]
        if valid:
            results.extend(self._sample(valid[0]["id"]))
        return results

    def _sample(self, dataset: str) -> list[SearchResult]:
        try:
            splits = get_json(
                self._client,
                self._limiter,
                f"{ROWS_API}/splits",
                {"dataset": dataset},
                label="Hugging Face datasets server",
                headers=self._headers,
            )
            first = splits["splits"][0]
            rows = get_json(
                self._client,
                self._limiter,
                f"{ROWS_API}/first-rows",
                {
                    "dataset": dataset,
                    "config": first["config"],
                    "split": first["split"],
                },
                label="Hugging Face datasets server",
                headers=self._headers,
            )
        except ProviderError, KeyError, IndexError, TypeError:
            return []
        samples = rows.get("rows") if isinstance(rows, dict) else None
        if not isinstance(samples, list):
            return []
        return [
            _row(dataset, first, i, item.get("row"))
            for i, item in enumerate(samples[:SAMPLE_ROWS])
            if isinstance(item, dict) and isinstance(item.get("row"), dict)
        ]


def _licence(card: dict[str, Any]) -> str:
    tags = card.get("tags")
    for tag in tags if isinstance(tags, list) else []:
        if isinstance(tag, str) and tag.startswith("license:"):
            return tag.removeprefix("license:")
    return "not stated on the card"


def _card(card: dict[str, Any]) -> SearchResult:
    dataset = card["id"]
    text = (
        f"Hugging Face dataset {dataset} by {card.get('author') or 'unknown author'}. "
        f"Licence tag: {_licence(card)}. "
        f"Downloads {card.get('downloads', '?')}, likes {card.get('likes', '?')}. "
        f"{str(card.get('description') or '')[:300]} "
        f"Source: huggingface.co/datasets/{dataset}. Licence per dataset; "
        "platform terms not verified."
    )
    return SearchResult(
        provider=HuggingFaceProvider.name,
        title=f"Hugging Face dataset: {dataset}",
        url=f"https://huggingface.co/datasets/{dataset}",
        origin=f"hf_dataset:{dataset}",
        source_type=SourceType.OFFICIAL_DOCUMENTATION,
        published_on=_day(str(card.get("lastModified") or "")),
        snippet=text[:500],
        record_text=text,
    )


def _row(
    dataset: str, split: dict[str, Any], index: int, row: dict[str, Any]
) -> SearchResult:
    body = json.dumps(row, ensure_ascii=False)[:1000]
    text = (
        f"Hugging Face dataset {dataset}, config {split['config']}, split "
        f"{split['split']}, sample row {index + 1}: {body}. "
        f"Source: huggingface.co/datasets/{dataset}. Licence per dataset."
    )
    return SearchResult(
        provider=HuggingFaceProvider.name,
        title=f"Sample row from {dataset} ({split['split']})",
        url=f"https://huggingface.co/datasets/{dataset}/viewer/{split['config']}/{split['split']}",
        origin=f"hf_row:{dataset}:{split['split']}:{index}",
        # Community data, not a government or publisher record: OTHER, not OFFICIAL.
        source_type=SourceType.OTHER,
        published_on=None,
        snippet=text[:500],
        record_text=text,
    )


def _day(value: str) -> date | None:
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None
