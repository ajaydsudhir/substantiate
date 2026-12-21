import httpx
import pytest

from substantiate.ingestion.fetcher import (
    ContentTypeRejected,
    Fetcher,
    HttpError,
    RobotsDisallowed,
    TooLarge,
    TooManyRedirects,
)


def no_check(url: str) -> None:
    """Commit 90 tests run against 127.0.0.1; commit 91 adds the real address check."""


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def make_fetcher(
    clock: FakeClock | None = None,
    *,
    min_interval_s: float = 0.0,
    max_bytes: int = 20_000_000,
    max_redirects: int = 5,
) -> Fetcher:
    clock = clock or FakeClock()
    return Fetcher(
        httpx.Client(timeout=5),
        check_url=no_check,
        min_interval_s=min_interval_s,
        max_bytes=max_bytes,
        max_redirects=max_redirects,
        clock=clock,
        sleep=clock.sleep,
    )


def test_fetches_html_from_local_server(local_server: str) -> None:
    result = make_fetcher().fetch(f"{local_server}/page")

    assert result.status == 200
    assert result.content_type == "text/html"
    assert b"Hello" in result.body


def test_follows_redirect_and_reports_final_url(local_server: str) -> None:
    result = make_fetcher().fetch(f"{local_server}/redirect")

    assert result.url == f"{local_server}/page"


def test_robots_disallow_blocks_fetch(local_server: str) -> None:
    with pytest.raises(RobotsDisallowed):
        make_fetcher().fetch(f"{local_server}/private/secret")


def test_http_error_is_raised_with_status(local_server: str) -> None:
    with pytest.raises(HttpError) as info:
        make_fetcher().fetch(f"{local_server}/missing")

    assert info.value.status == 404


def test_unlisted_content_type_is_rejected(local_server: str) -> None:
    with pytest.raises(ContentTypeRejected):
        make_fetcher().fetch(f"{local_server}/image")


def test_declared_size_over_limit_is_rejected(local_server: str) -> None:
    with pytest.raises(TooLarge):
        make_fetcher(max_bytes=1000).fetch(f"{local_server}/big")


def test_redirect_loop_stops_at_limit(local_server: str) -> None:
    with pytest.raises(TooManyRedirects):
        make_fetcher(max_redirects=3).fetch(f"{local_server}/loop")


def test_requests_to_one_host_wait_for_the_interval(local_server: str) -> None:
    clock = FakeClock()
    fetcher = make_fetcher(clock, min_interval_s=2.0)

    fetcher.fetch(f"{local_server}/page")
    fetcher.fetch(f"{local_server}/page")

    # The second request waits the full interval; the robots.txt check counts too.
    assert clock.slept
    assert sum(clock.slept) >= 2.0 - 1e-9


def test_check_url_runs_before_every_hop() -> None:
    seen: list[str] = []

    def record(url: str) -> None:
        seen.append(url)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path == "/start":
            return httpx.Response(302, headers={"location": "/end"})
        return httpx.Response(200, headers={"content-type": "text/plain"}, text="ok")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    fetcher = Fetcher(client, check_url=record, min_interval_s=0, sleep=lambda _: None)

    fetcher.fetch("https://example.org/start")

    assert "https://example.org/start" in seen
    assert "https://example.org/end" in seen


@pytest.mark.parametrize(
    ("status", "allowed"),
    [(404, True), (410, True), (500, False), (503, False), (301, False)],
)
def test_robots_status_rules(status: int, allowed: bool) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(status)
        return httpx.Response(200, headers={"content-type": "text/plain"}, text="ok")

    fetcher = Fetcher(
        httpx.Client(transport=httpx.MockTransport(handler)),
        check_url=no_check,
        min_interval_s=0,
        sleep=lambda _: None,
    )
    if allowed:
        assert fetcher.fetch("https://example.org/page").status == 200
    else:
        with pytest.raises(RobotsDisallowed):
            fetcher.fetch("https://example.org/page")
