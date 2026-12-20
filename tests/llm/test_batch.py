import json
from decimal import Decimal

import pytest
from pydantic import BaseModel

from substantiate.llm import batch
from substantiate.llm.batch import BatchItem, build_jsonl, parse_output_lines
from substantiate.llm.types import LLMError


class Verdict(BaseModel):
    label: str


def item(custom_id: str, model: str = "openai/gpt-6-luna") -> BatchItem:
    return BatchItem(
        custom_id=custom_id,
        model=model,
        prompt=f"Check {custom_id}.",
        schema=Verdict,
        max_output_tokens=100,
    )


def test_each_line_is_an_openai_batch_request_without_provider_prefix() -> None:
    lines = build_jsonl([item("a"), item("b")]).decode().splitlines()

    first = json.loads(lines[0])
    assert len(lines) == 2
    assert first["custom_id"] == "a"
    assert first["method"] == "POST"
    assert first["url"] == "/v1/chat/completions"
    assert first["body"]["model"] == "gpt-6-luna"
    assert first["body"]["max_completion_tokens"] == 100
    assert first["body"]["response_format"]["json_schema"]["name"] == "Verdict"


def test_non_openai_model_is_refused() -> None:
    with pytest.raises(LLMError, match="openai models only"):
        build_jsonl([item("a", model="anthropic/claude-haiku-5-5")])


def test_output_lines_map_to_completions_and_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(batch.litellm, "cost_per_token", lambda **_: (0.001, 0.002))
    ok = {
        "custom_id": "a",
        "response": {
            "status_code": 200,
            "body": {
                "choices": [{"message": {"content": '{"label": "supports"}'}}],
                "usage": {
                    "prompt_tokens": 7,
                    "completion_tokens": 3,
                    "total_tokens": 10,
                },
            },
        },
        "error": None,
    }
    failed = {
        "custom_id": "b",
        "response": None,
        "error": {"code": "server_error"},
    }
    text = "\n".join(json.dumps(line) for line in [ok, failed]) + "\n"

    outcomes = parse_output_lines(
        text, {"a": "openai/gpt-6-luna", "b": "openai/gpt-6-luna"}
    )

    assert outcomes[0].error is None
    assert outcomes[0].completion is not None
    assert outcomes[0].completion.text == '{"label": "supports"}'
    assert outcomes[0].completion.usage.tokens == 10
    assert outcomes[0].completion.usage.cost_usd == Decimal("0.003")
    assert outcomes[1].completion is None
    assert "server_error" in (outcomes[1].error or "")


def test_submit_uploads_then_creates_batch(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: dict[str, dict[str, object]] = {}

    class Ref:
        def __init__(self, identifier: str) -> None:
            self.id = identifier

    def fake_create_file(**kwargs: object) -> Ref:
        calls["file"] = kwargs
        return Ref("file-123")

    def fake_create_batch(**kwargs: object) -> Ref:
        calls["batch"] = kwargs
        return Ref("batch-456")

    monkeypatch.setattr(batch.litellm, "create_file", fake_create_file)
    monkeypatch.setattr(batch.litellm, "create_batch", fake_create_batch)

    batch_id = batch.submit([item("a")])

    assert batch_id == "batch-456"
    assert calls["file"]["purpose"] == "batch"
    assert calls["batch"]["input_file_id"] == "file-123"
    assert calls["batch"]["endpoint"] == "/v1/chat/completions"
