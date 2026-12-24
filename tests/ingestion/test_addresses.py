import httpx
import pytest

from substantiate.ingestion.addresses import UnsafeAddress, public_only
from substantiate.ingestion.fetcher import Fetcher

HOSTILE_URLS = [
    "http://127.0.0.1/admin",
    "http://127.0.0.2:8080/",
    "http://10.0.0.5/",
    "http://172.16.4.1/",
    "http://192.168.1.10/",
    "http://169.254.169.254/latest/meta-data/",
    "http://0.0.0.0/",
    "http://100.64.0.1/",
    "http://[::1]/",
    "http://[fe80::1]/",
    "http://[fc00::1]/",
    "http://[::ffff:127.0.0.1]/",
]


@pytest.mark.parametrize("url", HOSTILE_URLS)
def test_private_and_loopback_literals_are_refused(url: str) -> None:
    with pytest.raises(UnsafeAddress):
        public_only(url)


@pytest.mark.parametrize(
    "url",
    ["file:///etc/passwd", "ftp://93.184.216.34/file", "gopher://93.184.216.34/"],
)
def test_non_http_schemes_are_refused(url: str) -> None:
    with pytest.raises(UnsafeAddress):
        public_only(url)


def test_public_literal_is_allowed() -> None:
    public_only("https://93.184.216.34/page")


def test_hostname_resolving_to_private_address_is_refused() -> None:
    def resolve(host: str, port: int) -> list[str]:
        return ["93.184.216.34", "10.1.2.3"]  # one public, one private answer

    with pytest.raises(UnsafeAddress, match="10.1.2.3"):
        public_only("https://example.org/", resolve=resolve)


def test_hostname_resolving_to_public_address_is_allowed() -> None:
    public_only("https://example.org/", resolve=lambda host, port: ["93.184.216.34"])


def test_unresolvable_host_is_refused() -> None:
    def resolve(host: str, port: int) -> list[str]:
        raise OSError("name not known")

    with pytest.raises(UnsafeAddress, match="cannot resolve"):
        public_only("https://nowhere.invalid/", resolve=resolve)


def test_redirect_to_private_address_is_never_requested() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.host == "93.184.216.34":
            return httpx.Response(302, headers={"location": "http://127.0.0.1/secret"})
        return httpx.Response(200, headers={"content-type": "text/plain"}, text="x")

    fetcher = Fetcher(
        httpx.Client(transport=httpx.MockTransport(handler)),
        check_url=public_only,
        min_interval_s=0,
        sleep=lambda _: None,
    )

    with pytest.raises(UnsafeAddress):
        fetcher.fetch("https://93.184.216.34/start")
    assert not any("127.0.0.1" in url for url in seen)


@pytest.mark.parametrize(
    "url", ["https://example.org:99999/", "https://example.org:abc/"]
)
def test_invalid_port_is_refused_as_unsafe_address(url: str) -> None:
    # Regression: parts.port raised ValueError, which broke the UnsafeAddress contract.
    with pytest.raises(UnsafeAddress, match="invalid port"):
        public_only(url, resolve=lambda host, port: ["93.184.216.34"])
