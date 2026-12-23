"""GitHub lookups for the scholarly worker: a repo's latest release and docs files.

A repository found by search is the project itself, so its release notes and its
docs/ pages are the primary sources for claims about versions and features. The
lookup returns URLs; the worker fetches and ingests them like any other source.
Each lookup is a costly call, so it counts against the worker's call bound.
"""

import re
from urllib.parse import quote

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.github import GitHubProvider

_REPO_ORIGIN = re.compile(r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)$")


class GitHubReleaseAndDocsLookup:
    name = "github"

    def __init__(self, provider: GitHubProvider, *, max_docs: int = 5) -> None:
        if max_docs < 0:
            raise ValueError("max_docs must not be negative")
        self._provider = provider
        self._max_docs = max_docs

    def applies(self, result: SearchResult) -> bool:
        return (
            result.source_type is SourceType.CODE_REPOSITORY
            and _REPO_ORIGIN.match(result.origin) is not None
        )

    def urls(self, result: SearchResult) -> list[str]:
        match = _REPO_ORIGIN.match(result.origin)
        if match is None:
            return []  # applies() already refuses these; kept for direct callers
        owner, repo = match.group(1), match.group(2)
        urls: list[str] = []
        release = self._provider.latest_release(owner, repo)
        if release is not None:
            urls.append(release.url)
        for path in self._provider.docs_files(owner, repo)[: self._max_docs]:
            urls.append(
                f"https://github.com/{owner}/{repo}/blob/HEAD/{quote(path, safe='/')}"
            )
        return urls
