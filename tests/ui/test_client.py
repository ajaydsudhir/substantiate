import httpx
import pytest

from substantiate.ui.client import ApiClient, ApiError


class _FakeHttp:
    """Answers each GET from a queue of responses, and records the calls."""

    def __init__(self, *responses: httpx.Response) -> None:
        self._responses = list(responses)
        self.calls = 0

    def get(self, path: str, headers: dict[str, str]) -> httpx.Response:
        self.calls += 1
        return self._responses.pop(0)


def _limited(retry_after: str = "0.01") -> httpx.Response:
    return httpx.Response(
        429,
        headers={"Retry-After": retry_after},
        json={"detail": "rate limit exceeded"},
    )


def test_waits_for_retry_after_and_then_succeeds() -> None:
    waits: list[float] = []
    http = _FakeHttp(_limited("3"), _limited("1"), httpx.Response(200, json={"a": 1}))
    client = ApiClient(http, sleep=waits.append)

    assert client._get("/v1/x") == {"a": 1}
    assert waits == [3.0, 1.0]
    assert http.calls == 3


def test_gives_up_after_the_retry_budget() -> None:
    http = _FakeHttp(*[_limited()] * 10)
    client = ApiClient(http, sleep=lambda _: None)

    with pytest.raises(ApiError, match="429"):
        client._get("/v1/x")
    assert http.calls == 1 + 5


def test_long_retry_after_is_capped() -> None:
    waits: list[float] = []
    http = _FakeHttp(_limited("3600"), httpx.Response(200, json={}))
    client = ApiClient(http, sleep=waits.append)

    client._get("/v1/x")
    assert waits == [30.0]


def test_other_errors_are_not_retried() -> None:
    http = _FakeHttp(httpx.Response(404, json={"detail": "not found"}))
    client = ApiClient(http, sleep=lambda _: None)

    with pytest.raises(ApiError, match="404"):
        client._get("/v1/x")
    assert http.calls == 1
