"""PDFs found on the web are read through the same path as uploads (task 4.1)."""

from collections.abc import Callable, Iterator, Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

pytest.importorskip("docling", reason="needs the ml dependency group")

from substantiate.agents import web_ingest  # noqa: E402
from substantiate.agents.search_ingest import IngestError  # noqa: E402
from substantiate.agents.web_ingest import make_web_ingest  # noqa: E402
from substantiate.domain.budget import Budget, Limits  # noqa: E402
from substantiate.domain.enums import Modality, SourceType  # noqa: E402
from substantiate.ingestion.fetcher import FetchResult  # noqa: E402
from substantiate.ingestion.page_store import PageStore  # noqa: E402
from substantiate.ingestion.parsers.pdf_document import StoredPdfReader  # noqa: E402
from substantiate.retrieval.interfaces import SearchResult  # noqa: E402
from substantiate.storage.orm import (  # noqa: E402
    EMBEDDING_DIMENSION,  # noqa: E402
    EvidenceRow,
)

RESULT = SearchResult(
    provider="tavily",
    title="Annual report",
    url="https://reports.example.org/annual.pdf",
    origin="https://reports.example.org/annual.pdf",
    source_type=SourceType.OFFICIAL_DOCUMENTATION,
    published_on=date(2026, 1, 5),
    snippet="",
)
BUDGET = Budget(
    limits=Limits(
        max_tokens=10_000,
        max_cost_usd=Decimal("1"),
        max_calls=10,
        max_seconds=600.0,
    )
)


class FakeEmbedder:
    dimension = EMBEDDING_DIMENSION

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [[1.0] + [0.0] * (EMBEDDING_DIMENSION - 1) for _ in texts]


class PdfFetcher:
    def __init__(self, body: bytes, content_type: str = "application/pdf") -> None:
        self._body = body
        self._content_type = content_type

    def fetch(self, url: str) -> FetchResult:
        return FetchResult(
            url=url, status=200, content_type=self._content_type, body=self._body
        )


@pytest.fixture
def engine(migrated_engine: Engine) -> Iterator[Engine]:
    yield migrated_engine


@pytest.fixture
def store(tmp_path: Path) -> PageStore:
    return PageStore(tmp_path / "pages")


def _ingest(engine: Engine, store: PageStore, body: bytes):
    return make_web_ingest(
        engine=engine,
        fetcher=PdfFetcher(body),
        embedder=FakeEmbedder(),
        pdf=StoredPdfReader(store),
    )


def _report_pdf(make_pdf_streams: Callable[[list[str]], bytes]) -> bytes:
    """A paragraph and a ruled 2 by 2 table; Docling finds a table only when ruled."""
    text = "BT /F1 12 Tf 72 740 Td (Revenue rose twelve percent.) Tj ET"
    cells = [
        "BT /F1 12 Tf 72 700 Td (Model) Tj ET",
        "BT /F1 12 Tf 220 700 Td (Score) Tj ET",
        "BT /F1 12 Tf 72 670 Td (Alpha) Tj ET",
        "BT /F1 12 Tf 220 670 Td (0.71) Tj ET",
    ]
    rules = [
        "66 715 m 366 715 l S",
        "66 685 m 366 685 l S",
        "66 655 m 366 655 l S",
        "66 655 m 66 715 l S",
        "216 655 m 216 715 l S",
        "366 655 m 366 715 l S",
    ]
    return make_pdf_streams([text + "\n" + "\n".join(cells + rules)])


def test_web_pdf_text_and_table_are_stored_with_page_images(
    engine: Engine,
    store: PageStore,
    make_pdf_streams: Callable[[list[str]], bytes],
) -> None:
    ingest = _ingest(engine, store, _report_pdf(make_pdf_streams))

    outcome = ingest(RESULT, RESULT.url, BUDGET)

    with Session(engine) as db:
        rows = list(
            db.scalars(
                select(EvidenceRow).where(EvidenceRow.id.in_(outcome.evidence_ids))
            )
        )
    modalities = {row.modality for row in rows}
    assert Modality.TEXT.value in modalities
    assert Modality.TABLE.value in modalities
    assert any("Revenue rose" in row.content for row in rows)
    assert any(row.location.get("page") == 1 for row in rows)
    assert any(store.root.rglob("page-*.png"))


def test_a_pdf_over_the_page_limit_is_refused_before_parsing(
    engine: Engine,
    store: PageStore,
    make_pdf_streams: Callable[[list[str]], bytes],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(web_ingest, "MAX_WEB_PDF_PAGES", 1)
    body = make_pdf_streams(["BT /F1 12 Tf 72 740 Td (Page one.) Tj ET", "BT ET"])
    ingest = _ingest(engine, store, body)

    with pytest.raises(IngestError, match="2 pages; the limit is 1"):
        ingest(RESULT, RESULT.url, BUDGET)


def test_an_unreadable_pdf_is_a_gap_not_a_crash(
    engine: Engine, store: PageStore
) -> None:
    ingest = _ingest(engine, store, b"%PDF-1.4 this is not a real document")

    with pytest.raises(IngestError, match="PDF is not readable"):
        ingest(RESULT, RESULT.url, BUDGET)
