"""Live check of the transcriber model ID and reply shape (plan R4). Costs a few cents.

Run on purpose: `uv run pytest -m live tests/llm/test_transcribe_live.py`.
Needs GEMINI_API_KEY in .env. It sends one second of silence, so it checks the route,
the model ID and the schema; it does not measure accuracy or timestamps on speech.
"""

import io
import wave
from decimal import Decimal

import pytest
from google import genai

from substantiate.llm.transcribe import GeminiTranscriber, Transcript
from substantiate.settings import Settings

pytestmark = pytest.mark.live


def _silence_wav(seconds: float = 1.0) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(16_000)
        writer.writeframes(b"\x00\x00" * int(16_000 * seconds))
    return buffer.getvalue()


def test_the_configured_model_returns_a_schema_valid_transcript() -> None:
    settings = Settings()
    if settings.gemini_api_key is None:
        pytest.skip("GEMINI_API_KEY is not set")
    client = genai.Client(api_key=settings.gemini_api_key.get_secret_value())
    transcriber = GeminiTranscriber(
        client,
        model=settings.transcriber_model,
        usd_per_minute=Decimal(settings.transcriber_usd_per_minute),
    )

    transcript = transcriber.transcribe(_silence_wav(), "audio/wav")

    assert isinstance(transcript, Transcript)
    assert all(s.end >= s.start for s in transcript.segments)
