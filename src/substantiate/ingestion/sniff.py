"""Upload type check: the declared type (file extension) must match the bytes.

The bytes decide. A name is not trusted: a file called `paper.pdf` that holds PNG bytes
is refused, and so is an unknown extension. Only the types the parsers accept are listed
here (phase 2). Parsing happens after this check, never before it.
"""

import io
import zipfile
from typing import Final

from substantiate.ingestion.parsers.code import CODE_EXTENSIONS

# Extension -> the sniffed kind it must match.
DECLARED: Final[dict[str, str]] = {
    ".pdf": "pdf",
    ".png": "png",
    ".jpg": "jpeg",
    ".jpeg": "jpeg",
    ".gif": "gif",
    ".webp": "webp",
    ".docx": "ooxml",
    ".pptx": "ooxml",
    ".xlsx": "ooxml",
    ".txt": "text",
    ".md": "text",
    ".csv": "text",
    ".tsv": "text",
    ".json": "text",
    ".html": "text",
    ".htm": "text",
    ".jsonl": "text",
    ".yaml": "text",
    ".yml": "text",
    ".xml": "text",
    ".eml": "text",
    ".mbox": "text",
    ".mp3": "mp3",
    ".wav": "wav",
    ".ogg": "ogg",
    ".flac": "flac",
    ".m4a": "mp4",
    ".mp4": "mp4",
    ".mov": "mp4",
    ".webm": "webm",
    ".mkv": "webm",
    ".dcm": "dicom",
    ".hl7": "text",
    **dict.fromkeys(CODE_EXTENSIONS, "text"),
}

# Office files are zip archives with this part; a plain zip has none.
_OOXML_PART = "[Content_Types].xml"
# A central directory this large is refused before it is read in full.
_MAX_ZIP_ENTRIES = 10_000


class UnsupportedUpload(Exception):
    """The file type is not supported, or the bytes do not match the declared type."""


def sniff(data: bytes) -> str:
    """The kind the bytes are, or "unknown". Reads only the first bytes, except for
    zip archives (central directory) and text (whole file, to check UTF-8)."""
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data.startswith(b"PK\x03\x04"):
        return "ooxml" if _has_ooxml_part(data) else "zip"
    if data.startswith(b"RIFF") and data[8:12] == b"WAVE":
        return "wav"
    if data.startswith((b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")):
        return "mp3"
    if data.startswith(b"OggS"):
        return "ogg"
    if data.startswith(b"fLaC"):
        return "flac"
    if data[4:8] == b"ftyp":
        return "mp4"
    if data.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm"
    if data[128:132] == b"DICM":
        return "dicom"
    if _is_text(data):
        return "text"
    return "unknown"


def check_upload(filename: str, data: bytes) -> str:
    """Return the kind of an accepted upload. Raises UnsupportedUpload otherwise."""
    if not filename:
        raise UnsupportedUpload("a filename is required")
    extension = _extension(filename)
    declared = DECLARED.get(extension)
    if declared is None:
        raise UnsupportedUpload(f"file type {extension or '(none)'} is not supported")
    found = sniff(data)
    if found != declared:
        raise UnsupportedUpload(f"declared {declared}, found {found}")
    return declared


def _extension(filename: str) -> str:
    dot = filename.rfind(".")
    return filename[dot:].lower() if dot > 0 else ""


def _is_text(data: bytes) -> bool:
    if b"\x00" in data:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def _has_ooxml_part(data: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = archive.namelist()
    except zipfile.BadZipFile:
        return False
    if len(names) > _MAX_ZIP_ENTRIES:
        return False
    return _OOXML_PART in names
