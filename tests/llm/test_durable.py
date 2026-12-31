import contextlib
from decimal import Decimal
from typing import Any

from pydantic import BaseModel

from substantiate.domain.budget import Usage
from substantiate.llm.durable import DurableCompleter
from substantiate.llm.types import RawCompletion


class Ping(BaseModel):
    ok: bool


class CountingCompleter:
    def __init__(self) -> None:
        self.calls = 0

    def complete(self, **_: Any) -> RawCompletion:
        self.calls += 1
        return RawCompletion(
            text='{"ok": true}',
            usage=Usage(tokens=12, cost_usd=Decimal("0.02"), calls=1),
        )


class DictStore:
    def __init__(self) -> None:
        self.data: dict[str, dict[str, Any]] = {}

    def get(self, key: str) -> dict[str, Any] | None:
        return self.data.get(key)

    def put(self, key: str, payload: dict[str, Any]) -> None:
        self.data.setdefault(key, payload)


def _call(completer: DurableCompleter, prompt: str = "p") -> RawCompletion:
    return completer.complete(
        model="m", prompt=prompt, schema=Ping, max_output_tokens=10
    )


def test_second_identical_call_is_answered_from_cache_with_same_usage() -> None:
    inner = CountingCompleter()
    completer = DurableCompleter(inner=inner, store=DictStore())

    first = _call(completer)
    second = _call(completer)

    assert inner.calls == 1
    assert second == first
    assert second.usage.cost_usd == Decimal("0.02")


def test_different_prompt_is_a_new_paid_call() -> None:
    inner = CountingCompleter()
    completer = DurableCompleter(inner=inner, store=DictStore())

    _call(completer, "a")
    _call(completer, "b")

    assert inner.calls == 2


def test_failed_call_is_not_cached() -> None:
    class Failing:
        def complete(self, **_: Any) -> RawCompletion:
            raise RuntimeError("provider down")

    store = DictStore()
    completer = DurableCompleter(inner=Failing(), store=store)
    with contextlib.suppress(RuntimeError):
        _call(completer)
    assert store.data == {}
