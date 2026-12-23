from collections.abc import Iterator, Sequence
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from substantiate.agents.search_ingest import IngestError
from substantiate.agents.web_ingest import PageFetcher, make_web_ingest
from substantiate.domain.budget import Budget, Limits
from substantiate.domain.enums import SourceType
from substantiate.ingestion.fetcher import FetchError, FetchResult
from substantiate.retrieval.interfaces import SearchResult
from substantiate.storage.orm import EvidenceRow, SourceRow

PAGE = (
    b"<html><body><h1>Tool X</h1><p>Tool X returns JSON when asked.</p></body></html>"
)
RESULT = SearchResult(
    provider="tavily",
    title="Tool X docs",
    url="https://docs.example.org/tool-x",
    origin="https://docs.example.org/tool-x",
    source_type=SourceType.OFFICIAL_DOCUMENTATION,
    published_on=date(2026, 1, 5),
    snippet="",
)
BUDGET = Budget(
    limits=Limits(
        max_tokens=10_000,
        max_cost_usd=Decimal("1"),
        max_calls=10,
        max_seconds=60.0,
    )
)


class FakeEmbedder:
    dimension = 1024

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [[1.0] + [0.0] * 1023 for _ in texts]


class FakeFetcher:
    def __init__(self, *, body: bytes = PAGE, content_type: str = "text/html") -> None:
        self._body = body
        self._content_type = content_type
        self.urls: list[str] = []

    def fetch(self, url: str) -> FetchResult:
        self.urls.append(url)
        return FetchResult(
            url=url, status=200, content_type=self._content_type, body=self._body
        )


class BrokenFetcher:
    def fetch(self, url: str) -> FetchResult:
        raise FetchError("timed out")


@pytest.fixture
def engine(migrated_engine: Engine) -> Iterator[Engine]:
    yield migrated_engine


def _ingest(engine: Engine, fetcher: PageFetcher):
    return make_web_ingest(engine=engine, fetcher=fetcher, embedder=FakeEmbedder())


def test_html_page_is_stored_as_evidence_and_charged_one_call(engine: Engine) -> None:
    fetcher = FakeFetcher()

    outcome = _ingest(engine, fetcher)(RESULT, RESULT.url, BUDGET)

    assert fetcher.urls == [RESULT.url]
    assert outcome.budget.spent.calls == 1
    assert len(outcome.evidence_ids) >= 1
    with Session(engine) as db:
        stored = db.scalar(select(func.count()).select_from(EvidenceRow))
        assert (stored or 0) >= 1
        assert db.scalar(select(SourceRow.origin)) == RESULT.origin


def test_same_page_twice_adds_no_new_rows(engine: Engine) -> None:
    ingest = _ingest(engine, FakeFetcher())
    first = ingest(RESULT, RESULT.url, BUDGET)
    second = ingest(RESULT, RESULT.url, BUDGET)

    assert set(first.evidence_ids) == set(second.evidence_ids)


def test_fetch_failure_becomes_an_ingest_error(engine: Engine) -> None:
    ingest = _ingest(engine, BrokenFetcher())

    with pytest.raises(IngestError, match="FetchError"):
        ingest(RESULT, RESULT.url, BUDGET)


def test_pdf_is_refused_as_a_gap(engine: Engine) -> None:
    ingest = _ingest(engine, FakeFetcher(content_type="application/pdf"))

    with pytest.raises(IngestError, match="not HTML"):
        ingest(RESULT, RESULT.url, BUDGET)


def test_page_without_text_is_refused(engine: Engine) -> None:
    ingest = _ingest(engine, FakeFetcher(body=b"<html></html>"))

    with pytest.raises(IngestError, match="no text"):
        ingest(RESULT, RESULT.url, BUDGET)
