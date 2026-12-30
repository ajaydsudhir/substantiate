import hashlib
import re
from datetime import date
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.spans import BoundingBox

_HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def normalise_text(text: str) -> str:
    """Collapse runs of whitespace so formatting changes do not change the hash."""
    return " ".join(text.split())


def content_hash(text: str) -> str:
    """SHA-256 of the normalised text, as lowercase hex."""
    return hashlib.sha256(normalise_text(text).encode("utf-8")).hexdigest()


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Source(_Model):
    id: UUID
    source_type: SourceType
    origin: str = Field(min_length=1, description="DOI, arXiv id, or URL of the work")
    publisher: str | None = None
    published_on: date | None = None
    version: str | None = None
    snapshot_sha256: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$", description="hash of the fetched bytes"
    )


class Location(_Model):
    page: int | None = Field(default=None, ge=1)
    section: str | None = None
    image_path: str | None = None  # relative to the page store; resolved in ingestion
    time_range: tuple[float, float] | None = (
        None  # audio and video: seconds, start, end
    )


class Evidence(_Model):
    id: UUID
    source_id: UUID
    parent_element_id: UUID | None = None
    content: str = Field(min_length=1)
    modality: Modality
    location: Location = Location()
    bbox: BoundingBox | None = None
    extraction_method: str = Field(min_length=1)
    content_hash: str

    @model_validator(mode="after")
    def check_identity(self) -> Self:
        if self.parent_element_id == self.id:
            raise ValueError("an element cannot be its own parent")
        if not _HASH_PATTERN.match(self.content_hash):
            raise ValueError("content_hash must be 64 lowercase hex characters")
        if self.content_hash != content_hash(self.content):
            raise ValueError("content_hash does not match content")
        return self
