"""Fetch one web document politely: robots.txt, rate limit, size and type limits.

Redirects are followed by hand, one hop at a time, so each hop goes through
`check_url` before any request is sent. Commit 91 supplies the address check.
`check_url` is required: there is no default, so a caller cannot skip the check
by omission.

robots.txt follows RFC 9309: a 4xx answer allows everything. A 5xx answer, a
redirect or a network failure disallows everything (conservative).
"""

import time
import urllib.robotparser
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

USER_AGENT = "substantiate/0.1 (evidence research prototype)"
DEFAULT_ALLOWED_TYPES = (
    "text/html",
    "text/plain",
    "application/pdf",
    "application/xhtml+xml",
)
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


class FetchError(Exception):
    """Base class for every refusal or failure of one fetch."""


class RobotsDisallowed(FetchError):
    pass


class ContentTypeRejected(FetchError):
    pass


class TooLarge(FetchError):
    pass


class TooManyRedirects(FetchError):
    pass


class TransportFailure(FetchError):
    """Timeout, DNS failure, refused or reset connection."""


class HttpError(FetchError):
    def __init__(self, url: str, status: int) -> None:
        super().__init__(f"{url} returned HTTP {status}")
        self.status = status


@dataclass(frozen=True)
class FetchResult:
    url: str  # final URL after redirects
    status: int
    content_type: str
    body: bytes


def _declared_size(value: str) -> int:
    """The Content-Length value, or 0 when it is malformed. The streamed byte count
    in `_read` still enforces the limit, so a bad header cannot bypass it."""
    try:
        return int(value)
    except ValueError:
        return 0


class Fetcher:
    def __init__(
        self,
        client: httpx.Client,
        *,
        check_url: Callable[[str], None],
        min_interval_s: float = 1.0,
        max_bytes: int = 20_000_000,
        allowed_types: tuple[str, ...] = DEFAULT_ALLOWED_TYPES,
        max_redirects: int = 5,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = client
        self._check_url = check_url
        self._min_interval = min_interval_s
        self._max_bytes = max_bytes
        self._allowed_types = allowed_types
        self._max_redirects = max_redirects
        self._clock = clock
        self._sleep = sleep
        self._last_request: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}

    def fetch(self, url: str) -> FetchResult:
        current = url
        try:
            for _ in range(self._max_redirects + 1):
                self._check_url(current)
                self._require_robots_allow(current)
                self._wait_for_host(current)
                with self._client.stream(
                    "GET",
                    current,
                    headers={"User-Agent": USER_AGENT},
                    follow_redirects=False,
                ) as response:
                    location = response.headers.get("location")
                    if response.status_code in REDIRECT_STATUSES and location:
                        current = urljoin(current, location)
                        continue
                    if response.status_code >= 400:
                        raise HttpError(current, response.status_code)
                    return self._read(current, response)
        except httpx.HTTPError as error:
            # Includes DecodingError (bad compressed body), not a TransportError.
            raise TransportFailure(f"{current}: {error}") from error
        raise TooManyRedirects(f"more than {self._max_redirects} redirects from {url}")

    def _read(self, url: str, response: httpx.Response) -> FetchResult:
        content_type = (
            response.headers.get("content-type", "").split(";")[0].strip().lower()
        )
        if content_type not in self._allowed_types:
            raise ContentTypeRejected(f"{url} has content type {content_type!r}")
        declared = response.headers.get("content-length")
        if declared is not None and _declared_size(declared) > self._max_bytes:
            raise TooLarge(f"{url} declares {declared} bytes")
        chunks: list[bytes] = []
        total = 0
        for chunk in response.iter_bytes():
            total += len(chunk)
            if total > self._max_bytes:
                raise TooLarge(f"{url} exceeds {self._max_bytes} bytes")
            chunks.append(chunk)
        return FetchResult(url, response.status_code, content_type, b"".join(chunks))

    def _wait_for_host(self, url: str) -> None:
        host = urlsplit(url).netloc
        last = self._last_request.get(host)
        if last is not None:
            remaining = self._min_interval - (self._clock() - last)
            if remaining > 0:
                self._sleep(remaining)
        self._last_request[host] = self._clock()

    def _require_robots_allow(self, url: str) -> None:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        parser = self._robots.get(origin)
        if parser is None:
            parser = self._load_robots(origin)
            self._robots[origin] = parser
        if not parser.can_fetch(USER_AGENT, url):
            raise RobotsDisallowed(f"robots.txt disallows {url}")

    def _load_robots(self, origin: str) -> urllib.robotparser.RobotFileParser:
        parser = urllib.robotparser.RobotFileParser()
        robots_url = f"{origin}/robots.txt"
        self._check_url(robots_url)
        self._wait_for_host(robots_url)
        try:
            with self._client.stream(
                "GET",
                robots_url,
                headers={"User-Agent": USER_AGENT},
                follow_redirects=False,
            ) as response:
                status = response.status_code
                body = response.read()[: self._max_bytes] if status < 300 else b""
        except httpx.HTTPError:
            status, body = 503, b""
        if status >= 500 or 300 <= status < 400:
            parser.parse(["User-agent: *", "Disallow: /"])
        elif status >= 400:
            parser.parse(["User-agent: *", "Allow: /"])
        else:
            parser.parse(body.decode("utf-8", "replace").splitlines())
        return parser
