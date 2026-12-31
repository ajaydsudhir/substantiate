import hashlib
from collections.abc import Iterator, Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from substantiate.agents.search_ingest import IngestError
from substantiate.agents.web_ingest import PageFetcher, make_web_ingest
from substantiate.domain.budget import Budget, Limits
from substantiate.domain.enums import SourceType
from substantiate.ingestion.fetcher import FetchError, FetchResult
from substantiate.ingestion.page_store import PageStore
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier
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
CHEAP = ("openai/gpt-6-luna",)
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


def test_pdf_is_refused_as_a_gap_when_no_pdf_reader_is_supplied(engine: Engine) -> None:
    ingest = _ingest(engine, FakeFetcher(content_type="application/pdf"))

    with pytest.raises(IngestError, match="not available"):
        ingest(RESULT, RESULT.url, BUDGET)


TABLE_PAGE = (
    b"<html><body><h1>Prices</h1><table>"
    b"<tr><th>Model</th><th>Score</th></tr>"
    b"<tr><td>Alpha</td><td>0.71</td></tr></table></body></html>"
)


def test_html_table_is_stored_as_a_table_with_its_cells(engine: Engine) -> None:
    ingest = _ingest(engine, FakeFetcher(body=TABLE_PAGE))

    outcome = ingest(RESULT, RESULT.url, BUDGET)

    with Session(engine) as db:
        modalities = set(
            db.scalars(
                select(EvidenceRow.modality).where(
                    EvidenceRow.id.in_(outcome.evidence_ids)
                )
            )
        )
    assert "table" in modalities


def test_page_without_text_is_refused(engine: Engine) -> None:
    ingest = _ingest(engine, FakeFetcher(body=b"<html></html>"))

    with pytest.raises(IngestError, match="no text"):
        ingest(RESULT, RESULT.url, BUDGET)


UNRATED = replace(RESULT, source_type=SourceType.OTHER)
MODEL_REASON = '{"rationale": "A page of unknown type with no named author."}'


def _model(reply: str) -> tuple[StructuredClient, ScriptedCompleter]:
    completer = ScriptedCompleter([reply])
    client = StructuredClient(
        completer=completer, models={Tier.CHEAP: CHEAP}, max_attempts=1
    )
    return client, completer


def _stored_rationale(engine: Engine, origin: str) -> tuple[str | None, str | None]:
    with Session(engine) as db:
        row = db.scalars(select(SourceRow).where(SourceRow.origin == origin)).one()
        return row.credibility_tier, row.credibility_rationale


def test_unrated_new_source_gets_the_model_rationale_and_no_tier(
    engine: Engine,
) -> None:
    client, completer = _model(MODEL_REASON)
    ingest = make_web_ingest(
        engine=engine, fetcher=FakeFetcher(), embedder=FakeEmbedder(), llm=client
    )

    outcome = ingest(UNRATED, UNRATED.url, BUDGET)

    assert len(completer.calls) == 1
    assert outcome.budget.spent.calls == 2  # the page fetch and the rationale
    assert _stored_rationale(engine, UNRATED.origin) == (
        "unrated",
        "A page of unknown type with no named author.",
    )


def test_rated_source_makes_no_model_call(engine: Engine) -> None:
    client, completer = _model(MODEL_REASON)
    ingest = make_web_ingest(
        engine=engine, fetcher=FakeFetcher(), embedder=FakeEmbedder(), llm=client
    )

    ingest(RESULT, RESULT.url, BUDGET)

    assert completer.calls == []


def test_without_a_client_the_rule_rationale_is_kept(engine: Engine) -> None:
    ingest = _ingest(engine, FakeFetcher())

    ingest(UNRATED, UNRATED.url, BUDGET)

    tier, rationale = _stored_rationale(engine, UNRATED.origin)
    assert tier == "unrated"
    assert rationale == "source type unknown"


def test_malformed_model_rationale_keeps_the_page_and_the_rule_rationale(
    engine: Engine,
) -> None:
    client, _ = _model('{"tier": "primary"}')  # extra key: the reply is malformed
    ingest = make_web_ingest(
        engine=engine, fetcher=FakeFetcher(), embedder=FakeEmbedder(), llm=client
    )

    outcome = ingest(UNRATED, UNRATED.url, BUDGET)

    assert len(outcome.evidence_ids) >= 1
    assert _stored_rationale(engine, UNRATED.origin) == (
        "unrated",
        "source type unknown",
    )


def must_find(store: PageStore, source_id: UUID) -> Path:
    found = store.find_snapshot(source_id)
    assert found is not None, "no snapshot stored"
    return found


def test_fetched_page_is_kept_as_snapshot_and_its_hash_is_on_the_source(
    engine: Engine, tmp_path
) -> None:
    store = PageStore(tmp_path)
    ingest = make_web_ingest(
        engine=engine, fetcher=FakeFetcher(), embedder=FakeEmbedder(), snapshots=store
    )

    ingest(RESULT, RESULT.url, BUDGET)

    with Session(engine) as db:
        row = db.scalars(
            select(SourceRow).where(SourceRow.origin == RESULT.origin)
        ).one()
        assert row.snapshot_sha256 == hashlib.sha256(PAGE).hexdigest()
    assert must_find(store, row.id).read_bytes() == PAGE


def test_without_a_store_no_snapshot_hash_is_recorded(engine: Engine) -> None:
    _ingest(engine, FakeFetcher())(RESULT, RESULT.url, BUDGET)

    with Session(engine) as db:
        row = db.scalars(
            select(SourceRow).where(SourceRow.origin == RESULT.origin)
        ).one()
    assert row.snapshot_sha256 is None
