"""Lazy figure description through the vision tier (ADR 0008).

Ingestion never calls this. A run calls `describe_figure` for a figure it needs,
and the description is stored as a child evidence row of the figure, with the
model and prompt version in `extraction_method`. A figure that already has a
stored description is not sent again. The gateway's record and replay cache
sits below this and covers repeated requests with identical inputs.

ADR 0008 keeps the vision model provisional until deferred check D1 runs, so
descriptions made before then may need recomputing. The stored method string
records which model made each one.
"""

from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from substantiate.domain.budget import Budget
from substantiate.domain.enums import Modality
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.llm.types import LLMClient, Tier
from substantiate.storage.orm import EvidenceRow
from substantiate.storage.repositories import EvidenceRepository

PROMPT_VERSION = "figure-describe-v1"
PROMPT = (
    "You describe one figure, table or chart from a document page. Describe only "
    "what is visible. Give the kind and a description of at most three sentences, "
    "with any numbers exactly as printed. If the image is unreadable, say so."
)
_VISION_PREFIX = "vision:"
OCR_PROMPT_VERSION = "image-ocr-v1"
OCR_PROMPT = (
    "Transcribe all text that is readable in the image, exactly as printed, keeping "
    "line breaks. Do not describe the image. If there is no text, return an empty "
    "string."
)
_OCR_PREFIX = "vision-ocr:"
NO_TEXT = "No readable text in the image."


class FigureDescription(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["chart", "table", "diagram", "photo", "other"]
    description: str = Field(min_length=1, max_length=1200)


class ImageText(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(default="", max_length=8000)


def _modality(kind: str) -> Modality:
    if kind == "chart":
        return Modality.CHART
    if kind == "table":
        return Modality.TABLE
    return Modality.FIGURE


def _stored_description(session: Session, figure_id: UUID) -> Evidence | None:
    return _stored_child(session, figure_id, _VISION_PREFIX)


def _stored_child(session: Session, parent_id: UUID, prefix: str) -> Evidence | None:
    row = session.scalars(
        select(EvidenceRow).where(
            EvidenceRow.parent_element_id == parent_id,
            EvidenceRow.extraction_method.startswith(prefix),
        )
    ).first()
    if row is None:
        return None
    return EvidenceRepository(session).get(row.id)


def describe_figure(
    session: Session,
    *,
    figure_id: UUID,
    image_png: bytes,
    client: LLMClient,
    budget: Budget,
) -> Evidence:
    """Return the stored description of a figure, creating it if absent.

    The gateway enforces `budget` before the call and raises BudgetExceeded when
    a call would cross a limit. A malformed reply raises MalformedOutputError
    after the gateway's retries, and nothing is stored.
    """
    cached = _stored_description(session, figure_id)
    if cached is not None:
        return cached

    figure = EvidenceRepository(session).get(figure_id)
    if figure is None:
        raise LookupError(f"no evidence row with id {figure_id}")

    result = client.generate(
        prompt=PROMPT,
        schema=FigureDescription,
        tier=Tier.VISION,
        budget=budget,
        images=(image_png,),
    )
    description = result.output
    child = Evidence(
        id=uuid4(),
        source_id=figure.source_id,
        parent_element_id=figure.id,
        content=description.description,
        modality=_modality(description.kind),
        location=figure.location,
        bbox=figure.bbox,
        extraction_method=f"{_VISION_PREFIX}{result.model}:{PROMPT_VERSION}",
        content_hash=content_hash(description.description),
    )
    stored, _ = EvidenceRepository(session).get_or_add(child)
    session.flush()
    return stored


def read_image_text(
    session: Session,
    *,
    image_id: UUID,
    image_bytes: bytes,
    client: LLMClient,
    budget: Budget,
) -> Evidence:
    """Return the stored OCR text of an image, creating it if absent.

    An image with no text stores NO_TEXT, so the call is not repeated. Budget and
    malformed-output errors behave as in describe_figure.
    """
    cached = _stored_child(session, image_id, _OCR_PREFIX)
    if cached is not None:
        return cached

    image = EvidenceRepository(session).get(image_id)
    if image is None:
        raise LookupError(f"no evidence row with id {image_id}")

    result = client.generate(
        prompt=OCR_PROMPT,
        schema=ImageText,
        tier=Tier.VISION,
        budget=budget,
        images=(image_bytes,),
    )
    text = result.output.text.strip() or NO_TEXT
    child = Evidence(
        id=uuid4(),
        source_id=image.source_id,
        parent_element_id=image.id,
        content=text,
        modality=Modality.TEXT,
        location=image.location,
        bbox=image.bbox,
        extraction_method=f"{_OCR_PREFIX}{result.model}:{OCR_PROMPT_VERSION}",
        content_hash=content_hash(text),
    )
    stored, _ = EvidenceRepository(session).get_or_add(child)
    session.flush()
    return stored
