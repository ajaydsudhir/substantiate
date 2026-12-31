"""EPO Open Patent Services (OPS): bibliographic search with titles and applicants.

Terms and limits (OPS v3.2 documentation 1.3.19 and the EPO terms and fair-use pages,
read 2026-12-31): a consumer key and secret are exchanged for a bearer token
(POST /3.2/auth/accesstoken, Basic auth, grant_type=client_credentials). Free use is
up to 4 GB of data per week. The fair-use charter asks for about 10 searches per minute
per IP address; this connector uses one request per 6 seconds. The OPS terms of use
were NOT verified in full (only the summary pages were read). Owner to confirm before
public use. Records cite EPO OPS and the publication number.

The search is CQL `ti=` (title index), with the biblio constituent so each hit carries
its title and applicant in the same response. Search runs only when the query names a
patent or invention word.
"""

import base64
import dataclasses
import re
import time
from typing import Any

import httpx
from defusedxml import ElementTree as ET

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError

TOKEN_URL = "https://ops.epo.org/3.2/auth/accesstoken"
SEARCH_URL = "https://ops.epo.org/3.2/rest-services/published-data/search/biblio"
CLAIMS_URL = "https://ops.epo.org/3.2/rest-services/published-data/publication/epodoc/{epodoc}/claims"
INTERVAL_S = 6.0
MAX_RESULTS = 3
MAX_QUERY_CHARS = 120
_NUMBER = re.compile(r"^([A-Z]{2})(\d+)")
_TRIGGER = re.compile(
    r"\b(patent|patents|patented|invention|inventions)\b", re.IGNORECASE
)


class EpoOpsProvider:
    name = "epo_ops"

    def __init__(
        self,
        client: httpx.Client,
        *,
        consumer_key: str,
        consumer_secret: str,
        clock: Any = time.monotonic,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        if not consumer_key.strip() or not consumer_secret.strip():
            raise ValueError("EPO OPS needs a consumer key and secret")
        self._client = client
        self._basic = base64.b64encode(
            f"{consumer_key}:{consumer_secret}".encode()
        ).decode()
        self._clock = clock
        self._token: str | None = None
        self._token_expires_at = 0.0
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        if not _TRIGGER.search(query):
            return []
        term = " ".join(_TRIGGER.sub(" ", query).split())[:MAX_QUERY_CHARS]
        if not term:
            return []
        token = self._bearer()
        self._limiter.wait()
        try:
            response = self._client.get(
                SEARCH_URL,
                params={"q": f'ti="{term}"'},
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/exchange+xml",
                    "X-OPS-Range": f"1-{MAX_RESULTS}",
                },
            )
        except httpx.HTTPError as error:
            raise ProviderError(
                f"EPO OPS request failed: {type(error).__name__}"
            ) from None
        if response.status_code == 404:  # OPS answers 404 when nothing matches
            return []
        if response.status_code >= 400:
            raise ProviderError(f"EPO OPS returned HTTP {response.status_code}")
        results = _documents(response.content)
        if results:
            claim = self._first_claim(token, results[0].origin.removeprefix("epo_ops:"))
            if claim:
                results[0] = _with_claim(results[0], claim)
        return results

    def _first_claim(self, token: str, number_id: str) -> str | None:
        """Claim 1 of the top hit. One extra request; a failure leaves the claim out
        and keeps the bibliographic record."""
        parts = _NUMBER.match(number_id)
        if parts is None:
            return None
        self._limiter.wait()
        try:
            response = self._client.get(
                CLAIMS_URL.format(epodoc=f"{parts[1]}.{parts[2]}"),
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/exchange+xml",
                },
            )
        except httpx.HTTPError:
            return None
        if response.status_code >= 400:
            return None
        return _first_claim_text(response.content)

    def _bearer(self) -> str:
        now = self._clock()
        if self._token is not None and now < self._token_expires_at - 60:
            return self._token
        self._limiter.wait()
        try:
            response = self._client.post(
                TOKEN_URL,
                headers={"Authorization": f"Basic {self._basic}"},
                data={"grant_type": "client_credentials"},
            )
        except httpx.HTTPError as error:
            raise ProviderError(
                f"EPO OPS token request failed: {type(error).__name__}"
            ) from None
        if response.status_code >= 400:
            raise ProviderError(f"EPO OPS token returned HTTP {response.status_code}")
        try:
            body = response.json()
            token = body["access_token"]
            expires_in = int(body.get("expires_in", 0))
        except ValueError, KeyError, TypeError:
            raise ProviderError("EPO OPS token response is not as documented") from None
        if not isinstance(token, str) or not token:
            raise ProviderError("EPO OPS token response has no token")
        self._token = token
        self._token_expires_at = now + expires_in
        return token


def _first_claim_text(xml: bytes) -> str | None:
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    for element in root.iter():
        if _is(element, "claim-text"):
            return " ".join("".join(element.itertext()).split())[:500] or None
    return None


def _with_claim(result: SearchResult, claim: str) -> SearchResult:
    text = f"{result.record_text} Claim 1: {claim}"
    return dataclasses.replace(result, snippet=text[:500], record_text=text)


def _documents(xml: bytes) -> list[SearchResult]:
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        raise ProviderError("EPO OPS response is not XML") from None
    found: list[SearchResult] = []
    for doc in root.iter():
        if not _is(doc, "exchange-document"):
            continue
        found.append(_result(doc))
        if len(found) == MAX_RESULTS:
            break
    return found


def _is(element: Any, name: str) -> bool:
    return isinstance(element.tag, str) and element.tag.split("}")[-1] == name


def _text(element: Any, name: str) -> str:
    for child in element.iter():
        if _is(child, name) and child.text:
            return " ".join(child.text.split())
    return ""


def _result(doc: Any) -> SearchResult:
    country = doc.get("country", "")
    number = doc.get("doc-number", "")
    kind = doc.get("kind", "")
    number_id = f"{country}{number}{kind}"
    titles = [child for child in doc.iter() if _is(child, "invention-title")]
    english = [t for t in titles if t.get("lang") == "en"]
    chosen = (english or titles)[:1]
    title = " ".join("".join(chosen[0].itertext()).split()) if chosen else ""
    applicant = next(
        (
            _text(child, "name")
            for child in doc.iter()
            if _is(child, "applicant-name") and _text(child, "name")
        ),
        "",
    )
    text = (
        f"EPO publication {number_id}: {title or 'title not given'}. "
        f"Applicant: {applicant or 'not given'}. Source: EPO Open Patent Services, "
        f"https://ops.epo.org/. Terms not fully verified."
    )
    return SearchResult(
        provider=EpoOpsProvider.name,
        title=f"EP/WO publication {number_id}: {title}".strip(": "),
        url=f"https://worldwide.espacenet.com/patent/search?q=pn%3D{number_id}",
        origin=f"epo_ops:{number_id}",
        source_type=SourceType.OFFICIAL_REPORT,
        published_on=None,
        snippet=text[:500],
        record_text=text,
    )
