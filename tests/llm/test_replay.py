from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.replay import RecordReplayCompleter, ReplayMissError, request_key


class Verdict(BaseModel):
    label: str


def call(
    completer: RecordReplayCompleter,
    *,
    model: str = "m/one",
    prompt: str = "Check it.",
    schema: type[BaseModel] = Verdict,
    max_output_tokens: int = 50,
    images: tuple[bytes, ...] = (),
) -> str:
    return completer.complete(
        model=model,
        prompt=prompt,
        schema=schema,
        max_output_tokens=max_output_tokens,
        images=images,
    ).text


def test_second_identical_request_is_replayed_without_a_call(tmp_path: Path) -> None:
    inner = ScriptedCompleter(['{"label": "a"}'])
    completer = RecordReplayCompleter(inner=inner, directory=tmp_path)

    first = completer.complete(
        model="m/one", prompt="Check it.", schema=Verdict, max_output_tokens=50
    )
    second = completer.complete(
        model="m/one", prompt="Check it.", schema=Verdict, max_output_tokens=50
    )

    assert second == first  # text and usage both come back unchanged
    assert len(inner.calls) == 1


def test_replay_returns_the_recorded_usage(tmp_path: Path) -> None:
    inner = ScriptedCompleter(['{"label": "a"}'])
    completer = RecordReplayCompleter(inner=inner, directory=tmp_path)

    recorded = completer.complete(
        model="m", prompt="p", schema=Verdict, max_output_tokens=5
    )
    replayed = RecordReplayCompleter(
        inner=ScriptedCompleter([]), directory=tmp_path
    ).complete(model="m", prompt="p", schema=Verdict, max_output_tokens=5)

    assert replayed.usage == recorded.usage


@pytest.mark.parametrize(
    "change",
    [
        {"model": "m/two"},
        {"prompt": "Different prompt."},
        {"max_output_tokens": 51},
    ],
)
def test_any_change_to_the_request_is_a_new_key(
    tmp_path: Path, change: dict[str, Any]
) -> None:
    inner = ScriptedCompleter(['{"label": "a"}', '{"label": "b"}'])
    completer = RecordReplayCompleter(inner=inner, directory=tmp_path)
    call(completer)

    call(completer, **change)

    assert len(inner.calls) == 2


def test_replay_only_mode_refuses_a_missing_reply(tmp_path: Path) -> None:
    inner = ScriptedCompleter([])
    completer = RecordReplayCompleter(inner=inner, directory=tmp_path, replay_only=True)

    with pytest.raises(ReplayMissError):
        call(completer)

    assert inner.calls == []


def test_request_key_is_stable_across_processes_for_same_input() -> None:
    first = request_key(model="m", prompt="p", schema=Verdict, max_output_tokens=5)
    second = request_key(model="m", prompt="p", schema=Verdict, max_output_tokens=5)

    assert first == second
    assert len(first) == 64  # sha256 hex digest


def test_text_only_request_key_is_unchanged_by_image_support() -> None:
    # Pinned before images were added. Changing this value orphans every
    # recording made before the change.
    key = request_key(model="m", prompt="p", schema=Verdict, max_output_tokens=10)

    assert key == "80b19e2ef0a7b9e0575338a5d39b85b6bc963de75a2ead67fcc6fe4071cb2621"


def test_image_bytes_are_part_of_the_key() -> None:
    base: dict[str, Any] = {
        "model": "m",
        "prompt": "p",
        "schema": Verdict,
        "max_output_tokens": 10,
    }

    with_one = request_key(**base, images=(b"\x89PNG-a",))
    with_other = request_key(**base, images=(b"\x89PNG-b",))

    assert with_one != with_other
    assert with_one != request_key(**base)


def test_image_request_is_recorded_and_replayed(tmp_path: Path) -> None:
    inner = ScriptedCompleter(['{"label": "a"}'])
    completer = RecordReplayCompleter(inner=inner, directory=tmp_path)

    call(completer, images=(b"\x89PNG-a",))
    call(completer, images=(b"\x89PNG-a",))

    assert len(inner.calls) == 1
    assert inner.calls[0].image_count == 1
