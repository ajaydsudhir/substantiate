"""SEC EDGAR: a company's filings by form, and its XBRL facts with filing URLs.

Endpoints, no key needed:
- `www.sec.gov/files/company_tickers.json` maps ticker and name to CIK.
- `data.sec.gov/submissions/CIK{cik}.json` lists a company's recent filings.
- `data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json` lists its XBRL facts.

The SEC asks every client to declare a User-Agent ("Name email") and caps access at
10 requests a second. The User-Agent comes from configuration and is never a default
here. A query names a company (ticker or name), optionally followed by a form.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
# The directory listing is an archive path; `-index.htm` is the filing's index page.
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{document}"
INDEX_URL = (
    "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{accession_id}-index.htm"
)
# 10 requests a second is the SEC cap. Stay just under it.
INTERVAL_S = 0.11
FORMS = frozenset({"10-K", "10-Q", "8-K", "20-F", "6-K", "S-1"})
_ACCESSION = re.compile(r"^\d{10}-\d{2}-\d{6}$")


@dataclass(frozen=True)
class SecFact:
    """One XBRL fact, with the index page of the filing that reported it."""

    concept: str
    value: float
    unit: str
    period_end: date
    filed: date
    form: str
    accession: str
    url: str


class SecEdgarProvider:
    name = "sec_edgar"

    def __init__(
        self,
        client: httpx.Client,
        *,
        user_agent: str,
        max_results: int = 5,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        if not user_agent.strip():
            raise ValueError('SEC requires a User-Agent: "Name email"')
        if max_results < 1:
            raise ValueError("max_results must be at least 1")
        self._client = client
        self._headers = {"User-Agent": user_agent.strip()}
        self._max_results = max_results
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        """Recent filings for the company a question names. A form name in the query
        (for example 10-K) narrows the list. The query can be a sentence: the company
        is found from its words, by ticker or by name."""
        words = query.split()
        if not words:
            raise ValueError("query must not be blank")
        form = next((w.upper() for w in words if w.upper() in FORMS), None)
        rest = [w for w in words if w.upper() != form]
        resolved = _resolve_words(rest, self._tickers())
        if resolved is None:
            return []
        return self._filings(*resolved, form=form)

    def filings(self, company: str, *, form: str | None = None) -> list[SearchResult]:
        resolved = _resolve_words(company.split(), self._tickers())
        if resolved is None:
            return []
        return self._filings(*resolved, form=form)

    def _filings(self, cik: int, name: str, *, form: str | None) -> list[SearchResult]:
        data = self._get_json(SUBMISSIONS_URL.format(cik=_cik(cik)))
        recent = data.get("filings", {}).get("recent", {})
        results: list[SearchResult] = []
        for accession, filed_form, filed, document in zip(
            _column(recent, "accessionNumber"),
            _column(recent, "form"),
            _column(recent, "filingDate"),
            _column(recent, "primaryDocument"),
            strict=False,
        ):
            if form and filed_form != form:
                continue
            if not (isinstance(accession, str) and _ACCESSION.match(accession)):
                continue
            results.append(
                SearchResult(
                    provider=self.name,
                    title=f"{name} {filed_form} filed {filed}",
                    url=ARCHIVE_URL.format(
                        cik=cik, accession=_nodash(accession), document=document
                    ),
                    origin=f"sec:{_cik(cik)}:{accession}",
                    source_type=SourceType.OFFICIAL_REPORT,
                    published_on=_day(filed),
                    snippet=f"{name} {filed_form} filing, accession {accession}.",
                )
            )
            if len(results) == self._max_results:
                break
        return results

    def facts(self, company: str, concepts: Sequence[str]) -> list[SecFact]:
        """XBRL facts for the given us-gaap concepts, newest period first."""
        if not concepts:
            raise ValueError("concepts must not be empty")
        resolved = _resolve_words(company.split(), self._tickers())
        if resolved is None:
            return []
        cik, _ = resolved
        data = self._get_json(FACTS_URL.format(cik=_cik(cik)))
        taxonomy = data.get("facts", {}).get("us-gaap", {})
        found: list[SecFact] = []
        for concept in concepts:
            units = taxonomy.get(concept, {}).get("units", {})
            for unit, entries in units.items():
                for entry in entries:
                    fact = _fact(concept, unit, entry, cik)
                    if fact is not None:
                        found.append(fact)
        found.sort(key=lambda fact: (fact.period_end, fact.filed), reverse=True)
        return found[: self._max_results * len(concepts)]

    def _tickers(self) -> list[dict[str, Any]]:
        tickers = self._get_json(TICKERS_URL)
        return [row for row in tickers.values() if isinstance(row, dict)]

    def _get_json(self, url: str) -> dict[str, Any]:
        self._limiter.wait()
        response = self._client.get(url, headers=self._headers)
        response.raise_for_status()
        body = response.json()
        if not isinstance(body, dict):
            raise ProviderError("SEC response is not a JSON object")
        return body


def _resolve_words(
    words: Sequence[str], rows: Sequence[dict[str, Any]]
) -> tuple[int, str] | None:
    """CIK and name for the company named by `words`, or None.

    In order: the whole phrase as a ticker, then as part of a name; then each word as
    a ticker; then each word of four or more letters as a whole word of a name. The
    last step can match a common word that is also in a company name, so the caller
    should use company-specific words where it can.
    """
    if not words:
        raise ValueError("company must not be blank")
    phrase = " ".join(words).lower()
    for row in rows:
        if str(row.get("ticker", "")).lower() == phrase:
            return _row(row)
    for row in rows:
        if phrase in str(row.get("title", "")).lower():
            return _row(row)
    for word in words:
        for row in rows:
            if str(row.get("ticker", "")).lower() == word.lower():
                return _row(row)
    for word in words:
        if len(word) < 4:
            continue
        pattern = re.compile(rf"\b{re.escape(word.lower())}\b")
        for row in rows:
            if pattern.search(str(row.get("title", "")).lower()):
                return _row(row)
    return None


def _row(row: dict[str, Any]) -> tuple[int, str] | None:
    cik, name = row.get("cik_str"), row.get("title")
    if isinstance(cik, int) and isinstance(name, str):
        return cik, name
    return None


def _column(recent: dict[str, Any], key: str) -> list[Any]:
    values = recent.get(key)
    return values if isinstance(values, list) else []


def _fact(concept: str, unit: str, entry: Any, cik: int) -> SecFact | None:
    if not isinstance(entry, dict):
        return None
    value, end, filed = entry.get("val"), entry.get("end"), entry.get("filed")
    accession, form = entry.get("accn"), entry.get("form")
    if not (
        isinstance(value, int | float)
        and isinstance(accession, str)
        and _ACCESSION.match(accession)
        and isinstance(form, str)
    ):
        return None
    period_end, filed_on = _day(end), _day(filed)
    if period_end is None or filed_on is None:
        return None
    return SecFact(
        concept=concept,
        value=float(value),
        unit=unit,
        period_end=period_end,
        filed=filed_on,
        form=form,
        accession=accession,
        url=INDEX_URL.format(
            cik=cik, accession=_nodash(accession), accession_id=accession
        ),
    )


def _day(text: Any) -> date | None:
    try:
        return date.fromisoformat(text) if isinstance(text, str) else None
    except ValueError:
        return None


def _cik(cik: int) -> str:
    return f"{cik:010d}"


def _nodash(accession: str) -> str:
    return accession.replace("-", "")
