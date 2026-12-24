"""Hosts the fetcher must never request, whatever address they resolve to.

The list is `fetch_denylist.txt` in this package: one host per line, `#` starts a
comment. A host covers its subdomains. Each entry has a comment above it that says why
it is there, such as the site's terms or its request. Edit the file, then run the tests.
"""

from functools import cache
from importlib import resources
from urllib.parse import urlsplit

from substantiate.ingestion.fetcher import FetchError


class DeniedHost(FetchError):
    pass


def parse(text: str) -> frozenset[str]:
    hosts: set[str] = set()
    for raw in text.splitlines():
        entry = raw.split("#", 1)[0].strip().lower().lstrip("*").lstrip(".")
        if entry:
            hosts.add(entry)
    return frozenset(hosts)


@cache
def default() -> frozenset[str]:
    text = (
        resources.files(__package__).joinpath("fetch_denylist.txt").read_text("utf-8")
    )
    return parse(text)


def is_denied(url: str, hosts: frozenset[str]) -> bool:
    host = urlsplit(url).hostname or ""
    return any(host == entry or host.endswith("." + entry) for entry in hosts)
