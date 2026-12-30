"""A cassette written by the v0.1.0 release still replays with the current code.

The fixture was written by the v0.1.0 `http_replay` module (tag v0.1.0), against a fake
upstream. The current module must read it without calling upstream and return the same
status, content type and bytes. The request is re-keyed by the current code, so this
also checks that the key scheme did not change.
"""

import shutil
from pathlib import Path

import httpx
import pytest

from substantiate.http_replay import RecordReplayTransport, ReplayMissError, request_key

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "v010_cassette"
URL = "https://api.example.test/search?q=retrieval"
BODY = b'{"hits": [{"title": "Dense retrieval", "year": 2021}]}'


def _request() -> httpx.Request:
    return httpx.Request("GET", URL)


def _upstream_must_not_be_called(request: httpx.Request) -> httpx.Response:
    raise AssertionError("upstream was called for a recorded v0.1.0 request")


@pytest.fixture
def cassette_dir(tmp_path: Path) -> Path:
    (fixture,) = FIXTURE_DIR.glob("*.json")
    shutil.copy(fixture, tmp_path / fixture.name)
    return tmp_path


def test_the_current_key_scheme_still_names_the_v010_file() -> None:
    (fixture,) = FIXTURE_DIR.glob("*.json")
    assert fixture.stem == request_key(_request())


def test_a_v010_cassette_replays_without_calling_upstream(cassette_dir: Path) -> None:
    transport = RecordReplayTransport(
        inner=httpx.MockTransport(_upstream_must_not_be_called),
        directory=cassette_dir,
        replay_only=True,
    )
    response = httpx.Client(transport=transport).get(URL)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.content == BODY


def test_a_request_with_no_recording_is_still_a_miss(cassette_dir: Path) -> None:
    transport = RecordReplayTransport(
        inner=httpx.MockTransport(_upstream_must_not_be_called),
        directory=cassette_dir,
        replay_only=True,
    )
    with pytest.raises(ReplayMissError):
        httpx.Client(transport=transport).get(URL + "&page=2")
