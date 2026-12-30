"""Lazy transcript of stored media: timed child rows, budget, cache, and failures."""

from collections.abc import Iterator
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from substantiate.domain.budget import Budget, BudgetExceeded, Limits
from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Evidence, Location, Source, content_hash
from substantiate.ingestion import transcript as transcript_module
from substantiate.ingestion.transcript import NO_SPEECH, read_media_transcript
from substantiate.llm.transcribe import Transcript, TranscriptError
from substantiate.storage.orm import EvidenceRow
from substantiate.storage.repositories import EvidenceRepository, SourceRepository

MEDIA = b"ID3" + b"audio-bytes"
MAX_SECONDS = 3600.0


class FakeTranscriber:
    model = "fake-transcribe"
    usd_per_minute = Decimal("0.007")

    def __init__(self, reply: Transcript | Exception) -> None:
        self._reply = reply
        self.calls = 0

    def transcribe(self, audio: bytes, mime_type: str) -> Transcript:
        self.calls += 1
        if isinstance(self._reply, Exception):
            raise self._reply
        return self._reply


@pytest.fixture
def session(migrated_engine: Engine) -> Iterator[Session]:
    with Session(migrated_engine) as db:
        yield db
        db.rollback()


def _budget(max_seconds: float = 100_000, max_cost: str = "10") -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=100_000,
            max_cost_usd=Decimal(max_cost),
            max_calls=10,
            max_seconds=max_seconds,
        )
    )


def _media(session: Session, modality: Modality = Modality.AUDIO) -> Evidence:
    source = Source(
        id=uuid4(),
        source_type=SourceType.OTHER,
        origin=f"upload:{uuid4()}",
    )
    stored_source, _ = SourceRepository(session).get_or_add(source)
    text = f"Uploaded audio, {len(MEDIA)} bytes"
    media = Evidence(
        id=uuid4(),
        source_id=stored_source.id,
        content=text,
        modality=modality,
        location=Location(),
        extraction_method="media-parser",
        content_hash=content_hash(text),
    )
    stored, _ = EvidenceRepository(session).get_or_add(media)
    session.flush()
    return stored


def _segments(*pairs: tuple[float, float, str]) -> Transcript:
    return Transcript.model_validate(
        {
            "segments": [
                {"start": start, "end": end, "text": text} for start, end, text in pairs
            ]
        }
    )


def _run(session, media, transcriber, budget=None):
    return read_media_transcript(
        session,
        media_id=media.id,
        media_bytes=MEDIA,
        mime_type="audio/mp3",
        transcriber=transcriber,
        budget=budget or _budget(),
        max_seconds=MAX_SECONDS,
    )


def test_each_segment_is_a_text_child_with_its_time_range(session: Session) -> None:
    media = _media(session)
    transcriber = FakeTranscriber(
        _segments((0.0, 2.5, "Hello there."), (2.5, 6.0, "Second line."))
    )

    rows, budget = _run(session, media, transcriber)

    assert [(r.content, r.location.time_range) for r in rows] == [
        ("[0.00-2.50s] Hello there.", (0.0, 2.5)),
        ("[2.50-6.00s] Second line.", (2.5, 6.0)),
    ]
    assert all(r.parent_element_id == media.id for r in rows)
    assert all(r.modality is Modality.TRANSCRIPT for r in rows)
    assert rows[0].extraction_method == "transcript:fake-transcribe:transcript-v1"
    assert budget.spent.seconds == pytest.approx(6.0)


def test_a_second_request_returns_stored_segments_without_a_call(
    session: Session,
) -> None:
    media = _media(session)
    transcriber = FakeTranscriber(_segments((0.0, 1.0, "Once.")))

    first, _ = _run(session, media, transcriber)
    second, _ = _run(session, media, transcriber)

    assert [r.id for r in second] == [r.id for r in first]
    assert transcriber.calls == 1


def test_repeated_lines_at_different_times_are_both_stored(session: Session) -> None:
    media = _media(session)
    transcriber = FakeTranscriber(_segments((0.0, 1.0, "Yes."), (4.0, 5.0, "Yes.")))

    rows, _ = _run(session, media, transcriber)

    assert [r.location.time_range for r in rows] == [(0.0, 1.0), (4.0, 5.0)]
    assert len({r.content for r in rows}) == 2


def test_media_with_no_speech_stores_one_marker(session: Session) -> None:
    media = _media(session)
    transcriber = FakeTranscriber(_segments())

    rows, _ = _run(session, media, transcriber)
    _run(session, media, transcriber)

    assert [r.content for r in rows] == [f"[0.00-0.00s] {NO_SPEECH}"]
    assert transcriber.calls == 1


def test_a_budget_that_cannot_cover_the_worst_case_stops_before_the_call(
    session: Session,
) -> None:
    media = _media(session)
    transcriber = FakeTranscriber(_segments((0.0, 1.0, "x")))

    with pytest.raises(BudgetExceeded):
        _run(session, media, transcriber, budget=_budget(max_cost="0.01"))

    assert transcriber.calls == 0
    assert (
        session.scalars(
            select(EvidenceRow).where(EvidenceRow.parent_element_id == media.id)
        ).first()
        is None
    )


def test_an_unusable_reply_stores_nothing(session: Session) -> None:
    media = _media(session)
    transcriber = FakeTranscriber(TranscriptError("transcript reply does not match"))

    with pytest.raises(TranscriptError):
        _run(session, media, transcriber)

    assert (
        session.scalars(
            select(EvidenceRow).where(EvidenceRow.parent_element_id == media.id)
        ).first()
        is None
    )


def test_video_is_transcribed_from_its_extracted_audio_track(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}

    def fake_extract(video: bytes) -> bytes:
        seen["video"] = video
        return b"RIFF-extracted-wav"

    monkeypatch.setattr(transcript_module, "extract_audio", fake_extract)
    video = _media(session, modality=Modality.VIDEO)

    class MimeCapture(FakeTranscriber):
        def transcribe(self, audio: bytes, mime_type: str) -> Transcript:
            seen["audio"] = audio
            seen["mime"] = mime_type
            return super().transcribe(audio, mime_type)

    transcriber = MimeCapture(_segments((0.0, 1.0, "From video.")))
    rows, _ = read_media_transcript(
        session,
        media_id=video.id,
        media_bytes=MEDIA,
        mime_type="video/mp4",
        transcriber=transcriber,
        budget=_budget(),
        max_seconds=MAX_SECONDS,
    )

    assert seen["video"] == MEDIA
    assert seen["audio"] == b"RIFF-extracted-wav"
    assert seen["mime"] == "audio/wav"
    assert [r.content for r in rows] == ["[0.00-1.00s] From video."]
