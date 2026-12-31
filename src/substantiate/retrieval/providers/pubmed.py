"""PubMed and PubMed Central (NCBI E-utilities): search, abstracts, open-access text.

Keyless. An NCBI API key is optional: without one NCBI allows 3 requests a second,
with one 10. Requests send `tool=substantiate` and no personal email.

Each result is a paper with its abstract (abstract_only evidence). For the first
`full_text_limit` results that have a PMC copy, the JATS full text is fetched. It is
used only when the article states a licence (open access). The licence is each
article's own (NCBI policies: ncbi.nlm.nih.gov/home/about/policies, checked 2026-12-31).
"""

import json
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.ingestion.jats import is_open_access
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import (
    IntervalLimiter,
    ProviderError,
    fetch_bytes,
)
from substantiate.retrieval.providers.market import normalise_key

ESEARCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
EFETCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
PAGE = "https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
INTERVAL_NO_KEY_S = 0.34  # 3 requests a second
INTERVAL_KEY_S = 0.11  # 10 requests a second
LABEL = "PubMed"


@dataclass(frozen=True)
class _Article:
    pmid: str
    title: str
    abstract: str
    doi: str | None
    pmcid: str | None
    published_on: date | None


class PubMedProvider:
    name = "pubmed"

    def __init__(
        self,
        client: httpx.Client,
        *,
        api_key: str | None = None,
        max_results: int = 5,
        full_text_limit: int = 3,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        if max_results < 1:
            raise ValueError("max_results must be at least 1")
        if full_text_limit < 0:
            raise ValueError("full_text_limit must not be negative")
        self._client = client
        self._key = normalise_key(api_key)
        self._max_results = max_results
        self._full_text_limit = full_text_limit
        self._limiter = limiter or IntervalLimiter(
            INTERVAL_KEY_S if self._key else INTERVAL_NO_KEY_S
        )

    def _common(self) -> dict[str, Any]:
        params: dict[str, Any] = {"tool": "substantiate"}
        if self._key is not None:
            params["api_key"] = self._key
        return params

    def search(self, query: str) -> list[SearchResult]:
        if not query.strip():
            raise ValueError("query must not be blank")
        ids = self._ids(query)
        if not ids:
            return []
        articles = _articles(
            fetch_bytes(
                self._client,
                self._limiter,
                EFETCH,
                {
                    "db": "pubmed",
                    "id": ",".join(ids),
                    "retmode": "xml",
                    **self._common(),
                },
                label=LABEL,
            )
        )
        results: list[SearchResult] = []
        full_text_left = self._full_text_limit
        for article in articles:
            full_text = None
            if article.pmcid is not None and full_text_left > 0:
                full_text_left -= 1
                jats = fetch_bytes(
                    self._client,
                    self._limiter,
                    EFETCH,
                    {
                        "db": "pmc",
                        "id": article.pmcid,
                        "retmode": "xml",
                        **self._common(),
                    },
                    label=LABEL,
                )
                if is_open_access(jats):
                    full_text = jats
            results.append(_result(article, full_text))
        return results

    def _ids(self, query: str) -> list[str]:
        body = fetch_bytes(
            self._client,
            self._limiter,
            ESEARCH,
            {
                "db": "pubmed",
                "term": query,
                "retmax": self._max_results,
                "retmode": "json",
                **self._common(),
            },
            label=LABEL,
        )
        try:
            found = json.loads(body)["esearchresult"]
        except ValueError, KeyError, TypeError:
            raise ProviderError("PubMed search response is not as expected") from None
        if "ERROR" in found:
            raise ProviderError("PubMed returned an error for the search")
        ids = found.get("idlist")
        if not isinstance(ids, list):
            raise ProviderError("PubMed search response has no id list")
        return [str(item) for item in ids[: self._max_results]]


def _text(node: ET.Element | None) -> str:
    return " ".join("".join(node.itertext()).split()) if node is not None else ""


def _articles(data: bytes) -> list[_Article]:
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        raise ProviderError("PubMed article set is not well formed") from None
    articles: list[_Article] = []
    for entry in root.findall("PubmedArticle"):
        citation = entry.find("MedlineCitation")
        if citation is None or not _text(citation.find("PMID")):
            continue
        article = citation.find("Article")
        parts = []
        for part in citation.findall("Article/Abstract/AbstractText"):
            label = part.get("Label")
            text = _text(part)
            if text:
                parts.append(f"{label}: {text}" if label else text)
        ids = entry.findall("PubmedData/ArticleIdList/ArticleId")
        articles.append(
            _Article(
                pmid=_text(citation.find("PMID")),
                title=_text(article.find("ArticleTitle"))
                if article is not None
                else "",
                abstract=" ".join(parts),
                doi=_id(ids, "doi"),
                pmcid=_id(ids, "pmc"),
                published_on=_date(article),
            )
        )
    return articles


def _id(ids: list[ET.Element], kind: str) -> str | None:
    for node in ids:
        if node.get("IdType") == kind and _text(node):
            return _text(node)
    return None


def _date(article: ET.Element | None) -> date | None:
    if article is None:
        return None
    pub = article.find("Journal/JournalIssue/PubDate")
    year, month, day = (
        _text(pub.find(tag)) if pub is not None else ""
        for tag in ("Year", "Month", "Day")
    )
    if year.isdigit() and month.isdigit() and day.isdigit():
        try:
            return date(int(year), int(month), int(day))
        except ValueError:
            return None
    return None


def _result(article: _Article, full_text: bytes | None) -> SearchResult:
    page = PAGE.format(pmid=article.pmid)
    return SearchResult(
        provider=PubMedProvider.name,
        title=article.title or page,
        url=page,
        origin=f"https://doi.org/{article.doi}" if article.doi else page,
        source_type=SourceType.PEER_REVIEWED_PAPER,
        published_on=article.published_on,
        snippet=article.abstract,
        full_text_xml=full_text,
    )
