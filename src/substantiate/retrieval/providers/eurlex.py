"""EUR-Lex (Publications Office, CELLAR): EU legal acts by title. Keyless.

Terms (EUR-Lex reuse notice, and Commission Decision 2011/833/EU on the reuse of
Commission documents): reuse is free of charge, subject to copyright conditions. The
pasted legislation.gov.uk page (checked 2026-12-31) says EUR-Lex content is reused under
Decision 2011/833/EU. The decision's text and the EUR-Lex reuse notice were not readable
here, so the attribution wording is not confirmed. Check both before public release.
The SPARQL endpoint has no published key; no rate limit was found, so the pacing below
is this project's own cap.

This connector returns identification only: the CELEX number, the English title, the
date, and the EUR-Lex link. The legal text is not in CELLAR's title triples, and the
record says so. Words from the query are reduced to plain letters and digits before they
enter the SPARQL string, so the query cannot inject SPARQL.
"""

import re
from typing import Any
from urllib.parse import quote

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import day

ENDPOINT = "https://publications.europa.eu/webapi/rdf/sparql"
PAGE = "https://eur-lex.europa.eu/"
INTERVAL_S = 1.0
MAX_RESULTS = 3
MAX_TERMS = 3
_WORD = re.compile(r"[a-z0-9]{3,}")
_ENGLISH = "http://publications.europa.eu/resource/authority/language/ENG"


def title_terms(query: str) -> list[str]:
    """Lowercase letter-and-digit words of 3+ characters, at most MAX_TERMS."""
    words: list[str] = []
    for word in _WORD.findall(query.lower()):
        if word not in words:
            words.append(word)
    return words[:MAX_TERMS]


def build_query(terms: list[str]) -> str:
    """SPARQL for English-titled works whose title contains every term."""
    filters = " && ".join(f'CONTAINS(LCASE(STR(?title)), "{t}")' for t in terms)
    return (
        "PREFIX cdm: <http://publications.europa.eu/ontology/cdm#> "
        "SELECT ?celex ?title ?date WHERE { "
        "?work cdm:resource_legal_id_celex ?celex . "
        "?work cdm:work_date_document ?date . "
        "?expr cdm:expression_belongs_to_work ?work . "
        "?expr cdm:expression_title ?title . "
        f"?expr cdm:expression_uses_language <{_ENGLISH}> . "
        f"FILTER({filters}) "
        f"}} ORDER BY DESC(?date) LIMIT {MAX_RESULTS}"
    )


def _fetch(client: httpx.Client, limiter: IntervalLimiter, sparql: str) -> Any:
    """GET the SPARQL query; JSON results need the SPARQL JSON Accept header."""
    limiter.wait()
    headers = {"Accept": "application/sparql-results+json"}
    try:
        response = client.get(ENDPOINT, params={"query": sparql}, headers=headers)
    except httpx.HTTPError as error:
        raise ProviderError(f"EUR-Lex request failed: {type(error).__name__}") from None
    if response.status_code >= 400:
        raise ProviderError(f"EUR-Lex returned HTTP {response.status_code}")
    try:
        return response.json()
    except ValueError:
        raise ProviderError("EUR-Lex response is not JSON") from None


class EurLexProvider:
    name = "eurlex"

    def __init__(
        self, client: httpx.Client, *, limiter: IntervalLimiter | None = None
    ) -> None:
        self._client = client
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        if not query.strip():
            raise ValueError("query must not be blank")
        terms = title_terms(query)
        if not terms:
            return []
        body = _fetch(self._client, self._limiter, build_query(terms))
        acts = (_act_result(row) for row in _bindings(body))
        return [act for act in acts if act is not None]


def _bindings(body: Any) -> list[dict[str, Any]]:
    if not isinstance(body, dict):
        raise ProviderError("EUR-Lex response is not a JSON object")
    results = body.get("results")
    rows = results.get("bindings") if isinstance(results, dict) else None
    if not isinstance(rows, list):
        raise ProviderError("EUR-Lex response has no bindings list")
    return [row for row in rows if isinstance(row, dict)]


def _value(row: dict[str, Any], key: str) -> str | None:
    cell = row.get(key)
    value = cell.get("value") if isinstance(cell, dict) else None
    return value if isinstance(value, str) else None


def _act_result(row: dict[str, Any]) -> SearchResult | None:
    celex, title = _value(row, "celex"), _value(row, "title")
    if celex is None or title is None:
        return None
    dated = _value(row, "date")
    url = f"{PAGE}legal-content/EN/TXT/?uri=CELEX:{quote(celex, safe='')}"
    text = (
        f"EU legal act {celex}: {title} (dated {dated or 'not given'}). "
        f"Identification only; the full text is at {url}. Source: EUR-Lex, "
        "Publications Office of the EU (CELLAR)."
    )
    return SearchResult(
        provider=EurLexProvider.name,
        title=f"EU act {celex}: {title}",
        url=url,
        origin=f"eurlex:{celex}",
        source_type=SourceType.OFFICIAL_DOCUMENTATION,
        published_on=day(dated),
        snippet=text[:500],
        record_text=text,
    )
