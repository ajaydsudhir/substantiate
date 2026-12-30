"""Standalone images: stored whole as one evidence row, with no model call at upload.

The image bytes stay in the upload store. Its description and OCR text are created
later, on demand, as child evidence (see `ingestion/describe.py`). Uploads never call
a vision model: that would charge for images no answer uses (ADR 0008).
"""

from substantiate.domain.enums import Modality
from substantiate.ingestion.elements import Element
from substantiate.ingestion.parsers.base import ParseError


class ImageParser:
    kinds = frozenset({"png", "jpeg", "gif", "webp"})
    extensions = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp"})

    def parse(self, data: bytes, filename: str) -> list[Element]:
        """The filename is not used: it can carry personal data that must not reach a
        model provider through evidence text (ADR 0025)."""
        if not data:
            raise ParseError("image is empty")
        return [
            Element(
                text=f"Uploaded image, {len(data)} bytes",
                modality=Modality.FIGURE,
            )
        ]
