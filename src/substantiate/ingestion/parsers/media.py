"""Audio and video uploads: stored whole as one evidence row, with no model call.

Like images (2.10), the media bytes stay in the upload store. Its transcript is made
on demand as timed child evidence (see `ingestion/transcript.py`). Video is handled
the same way: the audio track is what gets transcribed, and extracting it needs
ffmpeg at transcription time, not at upload.
"""

from substantiate.domain.enums import Modality
from substantiate.ingestion.elements import Element
from substantiate.ingestion.parsers.base import ParseError

VIDEO_EXTENSIONS = frozenset({".mp4", ".mov", ".webm", ".mkv"})


class MediaParser:
    kinds = frozenset({"mp3", "wav", "ogg", "flac", "mp4", "webm"})
    extensions = frozenset(
        {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".mp4", ".mov", ".webm", ".mkv"}
    )

    def parse(self, data: bytes, filename: str) -> list[Element]:
        """The filename picks audio or video; it is not put in the evidence text
        (ADR 0025), so it never reaches a model provider through the text."""
        if not data:
            raise ParseError("media file is empty")
        name = filename.lower()
        is_video = any(name.endswith(ext) for ext in VIDEO_EXTENSIONS)
        return [
            Element(
                text=f"Uploaded {'video' if is_video else 'audio'}, {len(data)} bytes",
                modality=Modality.VIDEO if is_video else Modality.AUDIO,
            )
        ]
