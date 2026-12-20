from pathlib import Path

import pytest
from pydantic import BaseModel

from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.replay import RecordReplayCompleter, ReplayMissError, request_key


class Verdict(BaseModel):
    label: str


def call(completer: RecordReplayCompleter, **overrides: object) -> str:
    args: dict[str, object] = {
        "model": "m/one",
        "prompt": "Check it.",
        "schema": Verdict,
        "max_output_tokens": 50,
    }
    args.update(overrides)
    return completer.complete(**args).text  # type: ignore[arg-type]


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
    tmp_path: Path, change: dict[str, object]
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
