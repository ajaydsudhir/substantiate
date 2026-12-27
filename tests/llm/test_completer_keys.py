from typing import Any

import pytest
from pydantic import BaseModel

from substantiate.llm import litellm_completer
from substantiate.llm.litellm_completer import LiteLLMCompleter
from substantiate.llm.types import TransientError


class Reply(BaseModel):
    answer: str


def _capture(monkeypatch: pytest.MonkeyPatch, *, raises: Exception) -> list[dict]:
    calls: list[dict[str, Any]] = []

    def fake_completion(**kwargs: Any) -> None:
        calls.append(kwargs)
        raise raises

    monkeypatch.setattr(litellm_completer.litellm, "completion", fake_completion)
    # Treat the test error as a transient provider error.
    monkeypatch.setattr(litellm_completer, "_TRANSIENT_ERRORS", (RuntimeError,))
    return calls


def test_the_request_key_is_passed_for_its_provider_only(monkeypatch) -> None:
    calls = _capture(monkeypatch, raises=RuntimeError("boom"))
    completer = LiteLLMCompleter(api_keys={"openai": "sk-run-only"})

    with pytest.raises(TransientError):
        completer.complete(
            model="openai/m", prompt="p", schema=Reply, max_output_tokens=10
        )
    with pytest.raises(TransientError):
        completer.complete(
            model="anthropic/m", prompt="p", schema=Reply, max_output_tokens=10
        )

    assert calls[0]["api_key"] == "sk-run-only"
    assert "api_key" not in calls[1]  # no key for anthropic: LiteLLM reads the env


def test_provider_error_text_never_carries_the_key(monkeypatch) -> None:
    _capture(monkeypatch, raises=RuntimeError("401: bad key sk-run-only-VALUE"))
    completer = LiteLLMCompleter(api_keys={"openai": "sk-run-only-VALUE"})

    with pytest.raises(TransientError) as raised:
        completer.complete(
            model="openai/m", prompt="p", schema=Reply, max_output_tokens=10
        )

    assert "sk-run-only-VALUE" not in str(raised.value)
    assert "[redacted]" in str(raised.value)
