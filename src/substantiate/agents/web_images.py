"""Visual candidates from web images: search pages, fetch PNGs, store them as evidence.

A web image needs an evidence id before the worker can cite it, so each fetched image
is stored as a figure: its source is the page it came from, its text is the image's
description, and its image is the PNG itself. Only PNG is accepted: the page store
keeps PNG, and no image library is added for conversion.

Every step is a network call or a model call under the worker's bounds. Failures
become gaps, so one bad image does not end the worker.
"""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID, uuid4

import httpx
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.agents.interfaces import VisualCandidate
from substantiate.agents.web_ingest import PageFetcher, evidence_ids_of
from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Source
from substantiate.ingestion.elements import Element
from substantiate.ingestion.embedding import Embedder
from substantiate.ingestion.fetcher import FetchError
from substantiate.ingestion.page_store import PageStore, PageStoreError
from substantiate.ingestion.pipeline import ingest_elements
from substantiate.retrieval.interfaces import WebImage
from substantiate.retrieval.providers.base import CreditCapExceeded, ProviderError

EXTRACTION_METHOD = "web-image"
PNG_TYPE = "image/png"


class ImageSearch(Protocol):
    def search_images(self, query: str) -> list[WebImage]: ...


class ImageIngest(Protocol):
    def __call__(self, image: WebImage, png: bytes) -> UUID: ...


@dataclass(frozen=True)
class WebImages:
    """Callable for `MultimodalWorker(web=...)`: query -> (candidates, gaps)."""

    search: ImageSearch
    fetcher: PageFetcher
    ingest: ImageIngest
    limit: int = 2

    def __post_init__(self) -> None:
        if self.limit < 1:
            raise ValueError("limit must be at least 1")

    def __call__(
        self, query: str
    ) -> tuple[tuple[VisualCandidate, ...], tuple[str, ...]]:
        try:
            images = self.search.search_images(query)
        except (ProviderError, CreditCapExceeded, httpx.HTTPError) as error:
            return (), (f"web image search failed: {type(error).__name__}",)
        candidates: list[VisualCandidate] = []
        gaps: list[str] = []
        for image in images[: self.limit]:
            try:
                fetched = self.fetcher.fetch(image.url)
            except FetchError as error:
                gaps.append(f"web image not fetched: {type(error).__name__}")
                continue
            if fetched.content_type != PNG_TYPE:
                gaps.append(
                    f"web image is not PNG: {fetched.content_type or 'no type'}"
                )
                continue
            try:
                evidence_id = self.ingest(image, fetched.body)
            except PageStoreError as error:
                gaps.append(f"web image not stored: {error}")
                continue
            candidates.append(
                VisualCandidate(evidence_id=evidence_id, image=fetched.body)
            )
        return tuple(candidates), tuple(gaps)


def make_image_ingest(
    *, engine: Engine, store: PageStore, embedder: Embedder
) -> ImageIngest:
    """Store one web image as a figure: its PNG in the page store, its text embedded."""

    def ingest(image: WebImage, png: bytes) -> UUID:
        source = Source(
            id=uuid4(),
            source_type=SourceType.OTHER,
            origin=image.page_url,
            published_on=None,
        )
        image_path = store.save_crop(source.id, png)
        element = Element(
            text=image.description or f"Image on {image.page_url}",
            modality=Modality.FIGURE,
            image_path=image_path,
        )
        with Session(engine) as db:
            report = ingest_elements(
                db,
                source=source,
                elements=[element],
                extraction_method=EXTRACTION_METHOD,
                embedder=embedder,
            )
            ids = evidence_ids_of(db, report.source_id)
            db.commit()
        return ids[0]

    return ingest
