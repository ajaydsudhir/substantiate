"""Fetch denylist: named hosts are refused before any DNS lookup or request."""

import pytest

from substantiate.ingestion import denylist
from substantiate.ingestion.addresses import UnsafeAddress, public_only
from substantiate.ingestion.denylist import DeniedHost


def _no_lookup(host: str, port: int) -> list[str]:
    raise AssertionError(f"resolved {host}; a denied host must not be looked up")


@pytest.mark.parametrize(
    "url",
    [
        "https://blocked.example/page",
        "https://www.blocked.example/page",
        "https://deep.sub.blocked.example:8443/x?y=1",
        "HTTPS://Blocked.Example/",
    ],
)
def test_host_and_its_subdomains_are_denied(url: str) -> None:
    assert denylist.is_denied(url, frozenset({"blocked.example"}))


@pytest.mark.parametrize(
    "url",
    [
        "https://notblocked.example/",
        "https://blocked.example.org/",
        "https://example.org/blocked.example",
    ],
)
def test_similar_names_are_not_denied(url: str) -> None:
    assert not denylist.is_denied(url, frozenset({"blocked.example"}))


def test_parse_ignores_comments_blank_lines_and_wildcards() -> None:
    text = """
    # the site's terms forbid automated access
    Blocked.Example
    *.also-blocked.example   # trailing comment
    .third.example

    """
    assert denylist.parse(text) == frozenset(
        {"blocked.example", "also-blocked.example", "third.example"}
    )


def test_default_list_loads_from_the_package() -> None:
    assert isinstance(denylist.default(), frozenset)


def test_public_only_refuses_a_denied_host_without_a_lookup() -> None:
    with pytest.raises(DeniedHost):
        public_only(
            "https://blocked.example/doc",
            resolve=_no_lookup,
            denylist=frozenset({"blocked.example"}),
        )


def test_public_only_still_checks_addresses_for_other_hosts() -> None:
    def private(host: str, port: int) -> list[str]:
        return ["10.0.0.5"]

    with pytest.raises(UnsafeAddress, match="non-public"):
        public_only(
            "https://ok.example/doc",
            resolve=private,
            denylist=frozenset({"blocked.example"}),
        )


def test_denied_host_is_a_fetch_error() -> None:
    from substantiate.ingestion.fetcher import FetchError

    assert issubclass(DeniedHost, FetchError)
