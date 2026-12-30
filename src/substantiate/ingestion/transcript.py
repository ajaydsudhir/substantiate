"""Lazy transcript of stored audio or video, as timed child evidence (ADR 0008).

Ingestion never calls this. A run calls `read_media_transcript` for media it needs.
Each segment becomes a TEXT child of the media row with `time_range` in seconds. A
second call returns the stored segments without a model call. Media with no speech
stores one NO_SPEECH marker, so it is not sent again.

Budget: a worst-case estimate (`max_seconds` at the transcriber's rate) is checked
before the call, so an over-budget call never reaches the provider. The actual
charge is the end time of the last segment, which is a lower bound on the audio
length. The provider's bill is the reference; the R-run compares the two.
"""

import subprocess
import tempfile
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from substantiate.domain.budget import Budget, Usage
from substantiate.domain.enums import Modality
from substantiate.domain.evidence import Evidence, Location, content_hash
from substantiate.llm.transcribe import Transcriber
from substantiate.storage.orm import EvidenceRow
from substantiate.storage.repositories import EvidenceRepository

PROMPT_VERSION = "transcript-v1"
AUDIO_TIMEOUT_S = 300.0
NO_SPEECH = "No speech detected."
_PREFIX = "transcript:"
_SECONDS_PER_MINUTE = Decimal(60)


def read_media_transcript(
    session: Session,
    *,
    media_id: UUID,
    media_bytes: bytes,
    mime_type: str,
    transcriber: Transcriber,
    budget: Budget,
    max_seconds: float,
) -> tuple[list[Evidence], Budget]:
    """Return the timed transcript rows of a media item, and the budget after it.

    Raises BudgetExceeded before any call if the worst case would not fit, and
    TranscriptError (from llm.transcribe) if the reply is unusable. Nothing is stored
    in either case.
    """
    cached = _stored_children(session, media_id)
    if cached:
        return cached, budget

    media = EvidenceRepository(session).get(media_id)
    if media is None:
        raise LookupError(f"no evidence row with id {media_id}")
    if media.modality is Modality.VIDEO:
        media_bytes = extract_audio(media_bytes)
        mime_type = "audio/wav"

    rate = transcriber.usd_per_minute
    budget.check(
        Usage(
            cost_usd=Decimal(str(max_seconds)) / _SECONDS_PER_MINUTE * rate,
            seconds=max_seconds,
            calls=1,
        )
    )
    transcript = transcriber.transcribe(media_bytes, mime_type)
    seconds = max((segment.end for segment in transcript.segments), default=0.0)
    budget = budget.charge(
        Usage(
            cost_usd=Decimal(str(seconds)) / _SECONDS_PER_MINUTE * rate,
            seconds=seconds,
            calls=1,
        )
    )

    method = f"{_PREFIX}{transcriber.model}:{PROMPT_VERSION}"
    repository = EvidenceRepository(session)
    stored: list[Evidence] = []
    if not transcript.segments:
        stored.append(_store(repository, media, NO_SPEECH, (0.0, 0.0), method))
    for segment in transcript.segments:
        stored.append(
            _store(
                repository,
                media,
                segment.text,
                (segment.start, segment.end),
                method,
            )
        )
    session.flush()
    return stored, budget


def _store(
    repository: EvidenceRepository,
    media: Evidence,
    text: str,
    time_range: tuple[float, float],
    method: str,
) -> Evidence:
    """The segment's span is written into its text, so the text is unique per time.
    Evidence requires its hash to match its text, and the child hash is unique per
    parent: without the time, repeated lines such as "Yes." would collide."""
    start, end = time_range
    content = f"[{start:.2f}-{end:.2f}s] {text}"
    child = Evidence(
        id=uuid4(),
        source_id=media.source_id,
        parent_element_id=media.id,
        content=content,
        modality=Modality.TRANSCRIPT,
        location=Location(time_range=time_range),
        extraction_method=method,
        content_hash=content_hash(content),
    )
    stored, _ = repository.get_or_add(child)
    return stored


def _stored_children(session: Session, media_id: UUID) -> list[Evidence]:
    rows = session.scalars(
        select(EvidenceRow.id).where(
            EvidenceRow.parent_element_id == media_id,
            EvidenceRow.extraction_method.startswith(_PREFIX),
        )
    ).all()
    repository = EvidenceRepository(session)
    found = [repository.get(row_id) for row_id in rows]
    segments = [evidence for evidence in found if evidence is not None]
    return sorted(
        segments,
        key=lambda evidence: evidence.location.time_range or (0.0, 0.0),
    )


class MediaToolMissing(Exception):
    """ffmpeg is not installed on this host, so video cannot be transcribed."""


class MediaError(Exception):
    """Audio extraction failed. The message never includes the file or ffmpeg's output,
    which can name local paths."""


def extract_audio(video: bytes) -> bytes:
    """The audio track of a video as 16 kHz mono WAV.

    The file is written to a private temporary directory first, because some MP4 files
    keep their index at the end and cannot be read from a pipe. ffmpeg reads untrusted
    media here, so it must run in a sandbox in production (threat model, task 14.4).
    """
    with tempfile.TemporaryDirectory(prefix="substantiate-av-") as directory:
        source = Path(directory) / "input.bin"
        source.write_bytes(video)
        command = [
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-i",
            str(source),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "wav",
            "pipe:1",
        ]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                timeout=AUDIO_TIMEOUT_S,
                check=False,
            )
        except FileNotFoundError as error:
            raise MediaToolMissing("ffmpeg is not installed") from error
        except subprocess.TimeoutExpired as error:
            raise MediaError("audio extraction timed out") from error
    if completed.returncode != 0 or not completed.stdout:
        raise MediaError("audio extraction failed")
    return completed.stdout
