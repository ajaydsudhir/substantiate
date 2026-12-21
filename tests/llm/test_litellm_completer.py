from decimal import Decimal
from typing import Any

import litellm
import pytest
from pydantic import BaseModel

from substantiate.llm import litellm_completer
from substantiate.llm.litellm_completer import LiteLLMCompleter
from substantiate.llm.types import LLMError


class Verdict(BaseModel):
    label: str


def fake_response(text: str, *, total_tokens: int | None) -> litellm.ModelResponse:
    usage = (
        None
        if total_tokens is None
        else {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": total_tokens}
    )
    return litellm.ModelResponse(
        choices=[{"index": 0, "message": {"role": "assistant", "content": text}}],
        usage=usage,
    )


def test_maps_reply_usage_and_cost_from_litellm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, object] = {}

    def fake_completion(**kwargs: object) -> litellm.ModelResponse:
        seen.update(kwargs)
        return fake_response('{"label": "supports"}', total_tokens=8)

    monkeypatch.setattr(litellm_completer.litellm, "completion", fake_completion)
    monkeypatch.setattr(
        litellm_completer.litellm, "completion_cost", lambda **_: 0.00012
    )

    raw = LiteLLMCompleter(timeout_seconds=7).complete(
        model="anthropic/claude-haiku-5-5",
        prompt="Check it.",
        schema=Verdict,
        max_output_tokens=50,
    )

    assert raw.text == '{"label": "supports"}'
    assert raw.usage.tokens == 8
    assert raw.usage.cost_usd == Decimal("0.00012")
    assert seen["model"] == "anthropic/claude-haiku-5-5"
    assert seen["response_format"] is Verdict
    assert seen["max_tokens"] == 50
    assert seen["timeout"] == 7


def test_missing_usage_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        litellm_completer.litellm,
        "completion",
        lambda **_: fake_response("{}", total_tokens=None),
    )

    with pytest.raises(LLMError, match="no token usage"):
        LiteLLMCompleter().complete(
            model="m", prompt="p", schema=Verdict, max_output_tokens=5
        )


def test_unpriced_model_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        litellm_completer.litellm,
        "completion",
        lambda **_: fake_response("{}", total_tokens=4),
    )

    def no_price(**_: object) -> float:
        raise ValueError("model not in cost map")

    monkeypatch.setattr(litellm_completer.litellm, "completion_cost", no_price)

    with pytest.raises(LLMError, match="no price for unknown/model"):
        LiteLLMCompleter().complete(
            model="unknown/model", prompt="p", schema=Verdict, max_output_tokens=5
        )


PNG = b"\x89PNG\r\n\x1a\n" + b"rest-of-image"


def _capture_messages(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    seen: dict[str, Any] = {}

    def fake_completion(**kwargs: object) -> litellm.ModelResponse:
        seen.update(kwargs)
        return fake_response('{"label": "supports"}', total_tokens=8)

    monkeypatch.setattr(litellm_completer.litellm, "completion", fake_completion)
    monkeypatch.setattr(litellm_completer.litellm, "completion_cost", lambda **_: 0.0)
    return seen


def test_text_only_request_keeps_plain_string_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = _capture_messages(monkeypatch)

    LiteLLMCompleter().complete(
        model="m", prompt="Describe it.", schema=Verdict, max_output_tokens=50
    )

    assert seen["messages"] == [{"role": "user", "content": "Describe it."}]


def test_png_is_sent_as_a_base64_data_uri(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _capture_messages(monkeypatch)

    LiteLLMCompleter().complete(
        model="m",
        prompt="Describe it.",
        schema=Verdict,
        max_output_tokens=50,
        images=(PNG,),
    )

    content = seen["messages"][0]["content"]
    assert content[0] == {"type": "text", "text": "Describe it."}
    assert content[1]["type"] == "image_url"
    assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_unsupported_image_type_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    _capture_messages(monkeypatch)

    with pytest.raises(ValueError, match="PNG and JPEG"):
        LiteLLMCompleter().complete(
            model="m",
            prompt="x",
            schema=Verdict,
            max_output_tokens=50,
            images=(b"GIF89a....",),
        )
