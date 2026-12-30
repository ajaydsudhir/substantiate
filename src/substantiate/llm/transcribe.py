"""Audio transcription through the Gemini API, with timed segments (ADR 0021: API only).

The reply must match `Transcript`: segments with start and end in seconds, in order.
A reply that does not match raises TranscriptError and nothing is stored. The model
ID and the rate are settings. The live test (R4) confirms the model ID and timestamps.
"""

from decimal import Decimal
from typing import Protocol

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, Field, model_validator

PROMPT = (
    "Transcribe the speech in this audio. Return JSON with a list of segments. Each "
    "segment has start and end in seconds from the beginning, and the text spoken in "
    "that span, exactly as said. Do not add commentary. If there is no speech, return "
    "an empty list."
)
MAX_SEGMENTS = 5000


class TranscriptError(Exception):
    """The transcription call failed, or its reply does not match the schema.

    The message never includes the audio or the reply text."""


class _ReplySegment(BaseModel):
    start: float
    end: float
    text: str


class _Reply(BaseModel):
    segments: list[_ReplySegment]


class TranscriptSegment(BaseModel):
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    text: str = Field(min_length=1, max_length=2000)


class Transcript(BaseModel):
    segments: list[TranscriptSegment] = Field(max_length=MAX_SEGMENTS)

    @model_validator(mode="after")
    def _segments_are_ordered(self) -> Transcript:
        for segment in self.segments:
            if segment.end < segment.start:
                raise ValueError("a segment ends before it starts")
        return self


class Transcriber(Protocol):
    model: str
    usd_per_minute: Decimal

    def transcribe(self, audio: bytes, mime_type: str) -> Transcript: ...


class GeminiTranscriber:
    def __init__(
        self, client: genai.Client, *, model: str, usd_per_minute: Decimal
    ) -> None:
        self._client = client
        self.model = model
        self.usd_per_minute = usd_per_minute

    def transcribe(self, audio: bytes, mime_type: str) -> Transcript:
        try:
            response = self._client.models.generate_content(
                model=self.model,
                contents=[
                    types.Part.from_bytes(data=audio, mime_type=mime_type),
                    PROMPT,
                ],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=_Reply,
                ),
            )
        except genai_errors.APIError as error:
            raise TranscriptError(f"transcription call failed: {error.code}") from error
        try:
            reply = _Reply.model_validate_json(response.text or "")
            return Transcript.model_validate(reply.model_dump())
        except ValueError as error:
            raise TranscriptError(
                "transcript reply does not match the schema"
            ) from error
