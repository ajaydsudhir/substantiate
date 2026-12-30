"""Gemini transcriber: reply parsing, schema checks and the call shape (fake client)."""

from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest

from substantiate.llm.transcribe import GeminiTranscriber, Transcript, TranscriptError


class FakeModels:
    def __init__(self, text: str) -> None:
        self._text = text
        self.calls: list[dict[str, Any]] = []

    def generate_content(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return SimpleNamespace(text=self._text)


def _transcriber(text: str) -> tuple[GeminiTranscriber, FakeModels]:
    models = FakeModels(text)
    client: Any = SimpleNamespace(models=models)  # a stand-in for genai.Client
    transcriber = GeminiTranscriber(
        client,
        model="fake-transcribe",
        usd_per_minute=Decimal("0.007"),
    )
    return transcriber, models


def test_a_valid_reply_becomes_ordered_segments_and_the_call_asks_for_json() -> None:
    reply = (
        '{"segments": [{"start": 0.0, "end": 1.5, "text": "Hello."},'
        ' {"start": 1.5, "end": 3.0, "text": "Goodbye."}]}'
    )
    transcriber, models = _transcriber(reply)

    transcript = transcriber.transcribe(b"audio-bytes", "audio/mp3")

    assert [s.text for s in transcript.segments] == ["Hello.", "Goodbye."]
    call = models.calls[0]
    assert call["model"] == "fake-transcribe"
    assert call["config"].response_mime_type == "application/json"


@pytest.mark.parametrize(
    "reply",
    [
        "not json",
        '{"segments": [{"start": 2.0, "end": 1.0, "text": "backwards"}]}',
        '{"segments": [{"start": 0, "end": 1, "text": ""}]}',
    ],
)
def test_a_reply_that_breaks_the_schema_is_a_transcript_error(reply: str) -> None:
    transcriber, _ = _transcriber(reply)

    with pytest.raises(TranscriptError):
        transcriber.transcribe(b"audio-bytes", "audio/mp3")


def test_unknown_keys_are_ignored_so_the_gemini_schema_stays_valid() -> None:
    parsed = Transcript.model_validate_json('{"segments": [], "language": "en"}')

    assert parsed.segments == []


def test_the_schema_allows_an_empty_transcript() -> None:
    assert Transcript.model_validate_json('{"segments": []}').segments == []
