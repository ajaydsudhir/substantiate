"""ffmpeg audio extraction: a missing tool is clear; real extraction runs if present."""

import shutil
import subprocess

import pytest

from substantiate.ingestion import transcript as module
from substantiate.ingestion.transcript import MediaToolMissing, extract_audio


def test_a_missing_ffmpeg_is_reported_clearly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "")

    with pytest.raises(MediaToolMissing, match="ffmpeg is not installed"):
        extract_audio(b"not really a video")


def test_a_file_ffmpeg_cannot_read_gives_a_media_error_without_its_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg is not installed on this host")

    with pytest.raises(module.MediaError) as info:
        extract_audio(b"this is not media")

    assert "this is not media" not in str(info.value)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
def test_ffmpeg_extracts_a_wav_track_from_a_generated_video() -> None:
    video = subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=1:size=64x64:rate=5",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1",
            "-shortest",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            "-movflags",
            "frag_keyframe+empty_moov",
            "-f",
            "mp4",
            "pipe:1",
        ],
        capture_output=True,
        check=True,
    ).stdout

    wav = extract_audio(video)

    assert wav[:4] == b"RIFF" and wav[8:12] == b"WAVE"
