from pathlib import Path

import httpx
import pytest

from substantiate.http_replay import RecordReplayTransport, ReplayMissError


class CountingHandler:
    def __init__(self, body: bytes = b'{"ok": true}') -> None:
        self.calls = 0
        self.body = body

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        return httpx.Response(
            200, content=self.body, headers={"content-type": "application/json"}
        )


def client_for(
    handler: CountingHandler | FlakyHandler,
    directory: Path,
    *,
    replay_only: bool = False,
) -> httpx.Client:
    transport = RecordReplayTransport(
        inner=httpx.MockTransport(handler),
        directory=directory,
        replay_only=replay_only,
    )
    return httpx.Client(transport=transport)


def test_second_identical_request_is_served_from_disk(tmp_path: Path) -> None:
    handler = CountingHandler()
    client = client_for(handler, tmp_path)

    first = client.get("https://api.example.org/search?q=bm25")
    second = client.get("https://api.example.org/search?q=bm25")

    assert handler.calls == 1
    assert second.status_code == 200
    assert second.json() == first.json() == {"ok": True}
    assert second.headers["content-type"] == "application/json"


def test_binary_body_round_trips_exactly(tmp_path: Path) -> None:
    pdf_bytes = b"%PDF-1.7\x00\xff\xfe binary"
    handler = CountingHandler(body=pdf_bytes)
    client = client_for(handler, tmp_path)

    client.get("https://example.org/paper.pdf")
    replayed = client.get("https://example.org/paper.pdf")

    assert replayed.content == pdf_bytes
    assert handler.calls == 1


def test_different_url_or_body_is_a_different_request(tmp_path: Path) -> None:
    handler = CountingHandler()
    client = client_for(handler, tmp_path)

    client.get("https://example.org/a")
    client.get("https://example.org/b")
    client.post("https://example.org/a", json={"q": 1})
    client.post("https://example.org/a", json={"q": 2})

    assert handler.calls == 4


def test_request_headers_are_neither_keyed_nor_stored(tmp_path: Path) -> None:
    handler = CountingHandler()
    client = client_for(handler, tmp_path)
    secret = "sk-test-secret-value"

    client.get("https://api.example.org/x", headers={"x-api-key": secret})
    client.get("https://api.example.org/x", headers={"x-api-key": "rotated"})

    assert handler.calls == 1  # a rotated key still hits the same record
    stored = b"".join(path.read_bytes() for path in tmp_path.glob("*.json"))
    assert secret.encode() not in stored


def test_replay_only_refuses_a_missing_response(tmp_path: Path) -> None:
    handler = CountingHandler()
    client = client_for(handler, tmp_path, replay_only=True)

    with pytest.raises(ReplayMissError):
        client.get("https://example.org/never-recorded")

    assert handler.calls == 0


class FlakyHandler:
    """Answers 503 on the first call and 200 afterwards."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        if self.calls == 1:
            return httpx.Response(503, content=b"busy")
        return httpx.Response(200, content=b"ok")


def test_error_responses_are_not_recorded(tmp_path: Path) -> None:
    handler = FlakyHandler()
    client = client_for(handler, tmp_path)

    first = client.get("https://example.org/feed")
    second = client.get("https://example.org/feed")

    assert first.status_code == 503
    assert second.status_code == 200
    assert second.content == b"ok"
    assert handler.calls == 2  # the 503 was not replayed from disk
