"""Audio and video sniffing and the media parser: one whole-media element, no call."""

import pytest

from substantiate.domain.enums import Modality
from substantiate.ingestion.parsers.base import ParseError
from substantiate.ingestion.parsers.media import MediaParser
from substantiate.ingestion.parsers.registry import ParserRegistry
from substantiate.ingestion.sniff import UnsupportedUpload, check_upload, sniff

MP3 = b"ID3\x04\x00" + b"\x00" * 16
WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 16
OGG = b"OggS\x00\x02" + b"\x00" * 16
FLAC = b"fLaC\x00\x00\x00\x22" + b"\x00" * 16
MP4 = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 16
WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 16


@pytest.mark.parametrize(
    ("data", "kind", "name"),
    [
        (MP3, "mp3", "talk.mp3"),
        (WAV, "wav", "talk.wav"),
        (OGG, "ogg", "talk.ogg"),
        (FLAC, "flac", "talk.flac"),
        (MP4, "mp4", "clip.mp4"),
        (MP4, "mp4", "voice.m4a"),
        (WEBM, "webm", "clip.webm"),
    ],
)
def test_media_bytes_sniff_to_their_kind_and_pass_the_upload_check(
    data: bytes, kind: str, name: str
) -> None:
    assert sniff(data) == kind
    assert check_upload(name, data) == kind


def test_media_with_a_mismatched_extension_is_refused() -> None:
    with pytest.raises(UnsupportedUpload):
        check_upload("talk.mp3", WAV)


def test_audio_is_audio_and_video_is_video_by_extension() -> None:
    parser = MediaParser()

    audio = parser.parse(MP3, "talk.mp3")
    video = parser.parse(MP4, "clip.mp4")

    assert audio[0].modality is Modality.AUDIO
    assert video[0].modality is Modality.VIDEO
    assert audio[0].text == f"Uploaded audio, {len(MP3)} bytes"


def test_the_filename_is_not_in_the_evidence_text() -> None:
    element = MediaParser().parse(MP3, "patient-jane-doe.mp3")[0]

    assert "jane" not in element.text


def test_empty_media_is_refused() -> None:
    with pytest.raises(ParseError):
        MediaParser().parse(b"", "empty.mp3")


def test_registry_routes_media_by_kind_and_extension() -> None:
    registry = ParserRegistry([MediaParser()])

    assert registry.parse("mp4", MP4, "voice.m4a")[0].modality is Modality.AUDIO
