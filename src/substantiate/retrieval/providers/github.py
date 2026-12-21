"""GitHub REST: repository search, latest release, README and docs files.

Unauthenticated calls share a limit of 60 an hour per IP, too low for a worker.
A read-only token (spike 38, plan section 4) raises it to 5,000 an hour. The token
is sent as a header only. Owner and repository names become URL path segments, so
they are checked against GitHub's name rules before any request is made.
"""

import base64
import binascii
import re
from datetime import date
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError

GITHUB_API = "https://api.github.com"
MIN_INTERVAL_S = 1.0  # spacing for secondary limits, not a documented rule
_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
_DOC_SUFFIXES = (".md", ".rst", ".txt")


class GitHubProvider:
    name = "github"

    def __init__(
        self,
        client: httpx.Client,
        *,
        token: str | None = None,
        max_results: int = 5,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        if max_results < 1:
            raise ValueError("max_results must be at least 1")
        self._client = client
        self._token = token
        self._max_results = max_results
        self._limiter = limiter or IntervalLimiter(MIN_INTERVAL_S)

    def _get(
        self, path: str, params: dict[str, str | int] | None = None
    ) -> httpx.Response:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        self._limiter.wait()
        return self._client.get(f"{GITHUB_API}{path}", params=params, headers=headers)

    def search(self, query: str) -> list[SearchResult]:
        if not query.strip():
            raise ValueError("query must not be blank")
        response = self._get(
            "/search/repositories",
            {"q": query, "per_page": self._max_results},
        )
        response.raise_for_status()
        items = _json(response).get("items")
        if not isinstance(items, list):
            raise ProviderError("GitHub search response has no items list")
        return [_repository(item) for item in items if isinstance(item, dict)]

    def latest_release(self, owner: str, repo: str) -> SearchResult | None:
        _check_names(owner, repo)
        response = self._get(f"/repos/{owner}/{repo}/releases/latest")
        if response.status_code == 404:
            return None
        response.raise_for_status()
        body = _json(response)
        html_url = _str(body, "html_url")
        tag = _str(body, "tag_name")
        return SearchResult(
            provider="github",
            title=f"{owner}/{repo} {tag}",
            url=html_url,
            origin=f"https://github.com/{owner}/{repo}",
            source_type=SourceType.CODE_REPOSITORY,
            published_on=_date(body.get("published_at")),
            snippet=" ".join(str(body.get("body") or "").split())[:500],
        )

    def readme(self, owner: str, repo: str) -> str | None:
        """README text, decoded from UTF-8. None when the repository has none."""
        _check_names(owner, repo)
        response = self._get(f"/repos/{owner}/{repo}/readme")
        if response.status_code == 404:
            return None
        response.raise_for_status()
        body = _json(response)
        if body.get("encoding") != "base64" or not isinstance(body.get("content"), str):
            raise ProviderError("GitHub README is not base64 text")
        try:
            return base64.b64decode(body["content"]).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError) as error:
            raise ProviderError("GitHub README is not valid UTF-8") from error

    def docs_files(self, owner: str, repo: str) -> list[str]:
        """Paths of Markdown, reStructuredText and text files in docs/."""
        _check_names(owner, repo)
        response = self._get(f"/repos/{owner}/{repo}/contents/docs")
        if response.status_code == 404:
            return []
        response.raise_for_status()
        listing = response.json()
        if not isinstance(listing, list):
            raise ProviderError("GitHub docs listing is not a list")
        return [
            str(entry["path"])
            for entry in listing
            if isinstance(entry, dict)
            and entry.get("type") == "file"
            and str(entry.get("name", "")).lower().endswith(_DOC_SUFFIXES)
        ]


def _check_names(owner: str, repo: str) -> None:
    if not _NAME.match(owner) or not _NAME.match(repo):
        raise ValueError("owner and repo must be GitHub names (letters, digits, _ . -)")


def _json(response: httpx.Response) -> dict[str, Any]:
    body = response.json()
    if not isinstance(body, dict):
        raise ProviderError("GitHub response is not a JSON object")
    return body


def _str(body: dict[str, Any], key: str) -> str:
    value = body.get(key)
    if not isinstance(value, str) or not value:
        raise ProviderError(f"GitHub response lacks {key}")
    return value


def _repository(item: dict[str, Any]) -> SearchResult:
    html_url = _str(item, "html_url")
    description = item.get("description") or ""
    return SearchResult(
        provider="github",
        title=_str(item, "full_name"),
        url=html_url,
        origin=html_url,
        source_type=SourceType.CODE_REPOSITORY,
        published_on=None,
        snippet=" ".join(str(description).split()),
    )


def _date(value: object) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None
