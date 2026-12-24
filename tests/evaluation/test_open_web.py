import json
import shutil
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from substantiate.domain.budget import Budget, Limits
from substantiate.evaluation.dataset import Question
from substantiate.evaluation.open_web import (
    WebMode,
    open_web_client,
    recorded_count,
    snapshot_digest,
)
from substantiate.evaluation.runner import VariantAnswer, run_variant
from substantiate.http_replay import ReplayMissError

PAGE = "https://example.org/paper"
BODY = b"<html><body><p>Live page text.</p></body></html>"


class Live:
    """Stands in for the network: counts requests and serves fixed bodies."""

    def __init__(self) -> None:
        self.requests = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        return httpx.Response(
            200, headers={"content-type": "text/html"}, content=BODY, request=request
        )


class Refuse(httpx.BaseTransport):
    def handle_request(self, request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"replay went to the network: {request.url}")


def budget() -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=10_000,
            max_cost_usd=Decimal("1"),
            max_calls=100,
            max_seconds=60.0,
        )
    )


def test_record_saves_each_response_and_serves_repeats_from_disk(
    tmp_path: Path,
) -> None:
    live = Live()
    client = open_web_client(WebMode.RECORD, tmp_path, inner=httpx.MockTransport(live))

    first = client.get(PAGE).content
    second = client.get(PAGE).content

    assert first == second == BODY
    assert live.requests == 1
    assert recorded_count(tmp_path) == 1


def test_replay_reads_the_recording_with_the_network_disabled(tmp_path: Path) -> None:
    recorded = tmp_path / "recorded"
    open_web_client(WebMode.RECORD, recorded, inner=httpx.MockTransport(Live())).get(
        PAGE
    )

    replay = open_web_client(
        WebMode.REPLAY, recorded, inner=httpx.MockTransport(Live())
    )
    assert replay.get(PAGE).content == BODY


def test_replay_refuses_a_request_that_was_never_recorded(tmp_path: Path) -> None:
    client = open_web_client(WebMode.REPLAY, tmp_path, inner=Refuse())

    with pytest.raises(ReplayMissError):
        client.get("https://example.org/never-recorded")


class Fetching:
    """A variant whose answer is the text of a page fetched through the client."""

    name = "open-web-fixture"

    def __init__(self, client: httpx.Client) -> None:
        self._client = client

    def answer(self, question: Question, *, budget: Budget) -> VariantAnswer:
        text = self._client.get(PAGE).text
        return VariantAnswer(text=text, budget=budget, generator=None)


def question(qid: str) -> Question:
    return Question(id=qid, dataset="fixture", text=f"Question {qid}?")


def test_replayed_run_gives_the_same_output_bytes(tmp_path: Path) -> None:
    snapshot = tmp_path / "snapshot"
    questions = [question("1"), question("2")]
    recorded_out = tmp_path / "record.jsonl"
    replay_out = tmp_path / "replay.jsonl"

    run_variant(
        Fetching(
            open_web_client(WebMode.RECORD, snapshot, inner=httpx.MockTransport(Live()))
        ),
        questions,
        output=recorded_out,
        budget=budget(),
        seed=1,
    )
    run_variant(
        Fetching(open_web_client(WebMode.REPLAY, snapshot, inner=Refuse())),
        questions,
        output=replay_out,
        budget=budget(),
        seed=1,
    )

    assert recorded_out.read_bytes() == replay_out.read_bytes()
    assert [
        json.loads(line)["question_id"] for line in replay_out.read_text().splitlines()
    ] == ["1", "2"]


def test_snapshot_digest_changes_when_a_recording_changes(tmp_path: Path) -> None:
    open_web_client(WebMode.RECORD, tmp_path, inner=httpx.MockTransport(Live())).get(
        PAGE
    )
    before = snapshot_digest(tmp_path)

    shutil.rmtree(tmp_path)
    tmp_path.mkdir()
    open_web_client(
        WebMode.RECORD,
        tmp_path,
        inner=httpx.MockTransport(
            lambda request: httpx.Response(200, content=b"other", request=request)
        ),
    ).get(PAGE)

    assert snapshot_digest(tmp_path) != before
