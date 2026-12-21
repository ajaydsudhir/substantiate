import base64

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.domain.independence import lineage_key
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.github import GitHubProvider

TOKEN = "ghp_test_token_not_real"
REPO = {
    "full_name": "example/rag-tools",
    "html_url": "https://github.com/example/rag-tools",
    "description": "Tools  for\nretrieval",
}
RELEASE = {
    "tag_name": "v1.2.0",
    "html_url": "https://github.com/example/rag-tools/releases/tag/v1.2.0",
    "published_at": "2025-02-10T12:00:00Z",
    "body": "Faster   reranking.",
}


def _provider(
    handler: httpx.MockTransport, *, token: str | None = None
) -> GitHubProvider:
    return GitHubProvider(
        httpx.Client(transport=handler), token=token, limiter=IntervalLimiter(0.0)
    )


def test_search_maps_repositories() -> None:
    body = {"items": [REPO]}
    provider = _provider(httpx.MockTransport(lambda r: httpx.Response(200, json=body)))

    (result,) = provider.search("rag tools")

    assert result.title == "example/rag-tools"
    assert result.origin == "https://github.com/example/rag-tools"
    assert result.source_type is SourceType.CODE_REPOSITORY
    assert result.snippet == "Tools for retrieval"
    assert lineage_key(result.origin) == lineage_key(
        "https://www.github.com/example/rag-tools/"
    )


def test_latest_release_maps_tag_date_and_notes() -> None:
    provider = _provider(
        httpx.MockTransport(lambda r: httpx.Response(200, json=RELEASE))
    )

    release = provider.latest_release("example", "rag-tools")

    assert release is not None
    assert release.title == "example/rag-tools v1.2.0"
    assert release.published_on is not None
    assert release.published_on.isoformat() == "2025-02-10"
    assert release.snippet == "Faster reranking."


def test_repository_without_releases_is_none() -> None:
    provider = _provider(httpx.MockTransport(lambda r: httpx.Response(404)))

    assert provider.latest_release("example", "none") is None


def test_readme_is_decoded_from_base64() -> None:
    text = "# Title\nSome text.\n"
    body = {"encoding": "base64", "content": base64.b64encode(text.encode()).decode()}
    provider = _provider(httpx.MockTransport(lambda r: httpx.Response(200, json=body)))

    assert provider.readme("example", "rag-tools") == text


def test_docs_listing_keeps_only_documentation_files() -> None:
    listing = [
        {"name": "guide.md", "path": "docs/guide.md", "type": "file"},
        {"name": "api.RST", "path": "docs/api.RST", "type": "file"},
        {"name": "logo.png", "path": "docs/logo.png", "type": "file"},
        {"name": "adr", "path": "docs/adr", "type": "dir"},
    ]
    provider = _provider(
        httpx.MockTransport(lambda r: httpx.Response(200, json=listing))
    )

    assert provider.docs_files("example", "rag-tools") == [
        "docs/guide.md",
        "docs/api.RST",
    ]


def test_token_is_sent_as_a_bearer_header_only() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"items": []})

    _provider(httpx.MockTransport(handler), token=TOKEN).search("q")
    _provider(httpx.MockTransport(handler)).search("q")

    assert seen[0].headers["authorization"] == f"Bearer {TOKEN}"
    assert "authorization" not in seen[1].headers
    assert seen[0].headers["x-github-api-version"] == "2022-11-28"
    assert TOKEN not in str(seen[0].url)


@pytest.mark.parametrize("bad", ["../etc", "a/b", "", "x" * 101, "has space"])
def test_names_that_could_change_the_path_are_refused(bad: str) -> None:
    provider = _provider(httpx.MockTransport(lambda r: httpx.Response(500)))

    with pytest.raises(ValueError, match="GitHub names"):
        provider.latest_release(bad, "repo")
    with pytest.raises(ValueError, match="GitHub names"):
        provider.readme("owner", bad)


def test_readme_that_is_not_base64_text_is_a_provider_error() -> None:
    body = {"encoding": "utf-8", "content": "plain"}
    provider = _provider(httpx.MockTransport(lambda r: httpx.Response(200, json=body)))

    with pytest.raises(ProviderError, match="not base64"):
        provider.readme("example", "rag-tools")


def test_search_without_items_is_a_provider_error() -> None:
    provider = _provider(httpx.MockTransport(lambda r: httpx.Response(200, json={})))

    with pytest.raises(ProviderError, match="no items list"):
        provider.search("q")


def test_renamed_repository_is_not_followed_silently() -> None:
    # GitHub answers a renamed repository with 301. The provider raises rather
    # than follow a redirect to a new name the caller did not ask for.
    moved = httpx.Response(
        301, headers={"location": "https://api.github.com/repositories/1/readme"}
    )
    provider = _provider(httpx.MockTransport(lambda r: moved))

    with pytest.raises(httpx.HTTPStatusError):
        provider.readme("example", "old-name")
