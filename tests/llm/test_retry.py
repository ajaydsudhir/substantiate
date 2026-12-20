import litellm
import pytest
from pydantic import BaseModel
from tenacity import wait_none

from substantiate.llm import litellm_completer
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.litellm_completer import LiteLLMCompleter
from substantiate.llm.retry import RetryingCompleter
from substantiate.llm.types import Completer, TransientError


class Verdict(BaseModel):
    label: str


def call(completer: Completer) -> str:
    return completer.complete(
        model="m", prompt="p", schema=Verdict, max_output_tokens=5
    ).text


def test_transient_failures_are_retried_until_success() -> None:
    inner = ScriptedCompleter(
        [TransientError("429"), TransientError("503"), '{"label": "a"}']
    )
    completer = RetryingCompleter(inner, max_attempts=3, wait=wait_none())

    assert call(completer) == '{"label": "a"}'
    assert len(inner.calls) == 3


def test_gives_up_after_max_attempts_with_the_transient_error() -> None:
    inner = ScriptedCompleter([TransientError("a"), TransientError("b")])
    completer = RetryingCompleter(inner, max_attempts=2, wait=wait_none())

    with pytest.raises(TransientError, match="b"):
        call(completer)

    assert len(inner.calls) == 2


def test_other_errors_are_not_retried() -> None:
    inner = ScriptedCompleter([ValueError("bad request"), '{"label": "a"}'])
    completer = RetryingCompleter(inner, max_attempts=3, wait=wait_none())

    with pytest.raises(ValueError, match="bad request"):
        call(completer)

    assert len(inner.calls) == 1


@pytest.mark.parametrize(
    "error",
    [
        litellm.RateLimitError(message="429", llm_provider="anthropic", model="m"),
        litellm.Timeout(message="slow", model="m", llm_provider="anthropic"),
        litellm.ServiceUnavailableError(
            message="busy", llm_provider="anthropic", model="m"
        ),
    ],
)
def test_litellm_transient_errors_become_transient_error(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    def raise_error(**_: object) -> None:
        raise error

    monkeypatch.setattr(litellm_completer.litellm, "completion", raise_error)

    with pytest.raises(TransientError, match=type(error).__name__):
        LiteLLMCompleter().complete(
            model="m", prompt="p", schema=Verdict, max_output_tokens=5
        )


def test_litellm_bad_request_is_not_transient(monkeypatch: pytest.MonkeyPatch) -> None:
    def raise_error(**_: object) -> None:
        raise litellm.BadRequestError(message="bad", model="m", llm_provider="x")

    monkeypatch.setattr(litellm_completer.litellm, "completion", raise_error)

    with pytest.raises(litellm.BadRequestError):
        LiteLLMCompleter().complete(
            model="m", prompt="p", schema=Verdict, max_output_tokens=5
        )
