"""Scholarly text rules: full text first, abstract when no full text, own page else."""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from substantiate.agents.scholarly import (
    ABSTRACT_METHOD,
    JATS_METHOD,
    RECORD_METHOD,
    make_abstract_ingest,
    make_jats_ingest,
    scholarly_ingest,
)
from substantiate.agents.search_ingest import IngestError, IngestOutcome
from substantiate.domain.budget import Budget, Limits
from substantiate.domain.enums import SourceType
from substantiate.ingestion.fetcher import FetchError
from substantiate.retrieval.interfaces import SearchResult
from substantiate.storage.orm import EMBEDDING_DIMENSION, EvidenceRow


class _Recorder:
    def __init__(self, fail: Exception | None = None) -> None:
        self.calls: list[str] = []
        self._fail = fail

    def __call__(self, result: SearchResult, url: str, budget: Budget) -> IngestOutcome:
        self.calls.append(url)
        if self._fail is not None:
            raise self._fail
        return IngestOutcome(evidence_ids=(uuid4(),), budget=budget)


def _budget() -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=10, max_cost_usd=Decimal("1"), max_calls=10, max_seconds=10.0
        )
    )


def _result(
    *,
    snippet: str = "An abstract.",
    full_text: str | None = None,
    source_type: SourceType = SourceType.PEER_REVIEWED_PAPER,
) -> SearchResult:
    return SearchResult(
        provider="openalex",
        title="Paper",
        url="https://journal.example/p",
        origin="https://doi.org/10.1/x",
        source_type=source_type,
        published_on=date(2024, 1, 1),
        snippet=snippet,
        full_text_url=full_text,
    )


def test_full_text_is_read_and_the_abstract_is_not_stored() -> None:
    web, abstracts = _Recorder(), _Recorder()
    ingest = scholarly_ingest(web, abstracts)

    ingest(
        _result(full_text="https://oa.example/p.pdf"),
        "https://oa.example/p.pdf",
        _budget(),
    )

    assert web.calls == ["https://oa.example/p.pdf"]
    assert abstracts.calls == []


def test_abstract_is_used_when_the_full_text_cannot_be_read() -> None:
    web = _Recorder(fail=IngestError("PDF is not readable"))
    abstracts = _Recorder()
    ingest = scholarly_ingest(web, abstracts)

    ingest(
        _result(full_text="https://oa.example/p.pdf"),
        "https://oa.example/p.pdf",
        _budget(),
    )

    assert web.calls == ["https://oa.example/p.pdf"]
    assert abstracts.calls == ["https://oa.example/p.pdf"]


def test_abstract_is_used_without_any_fetch_when_no_full_text_is_known() -> None:
    web, abstracts = _Recorder(), _Recorder()
    ingest = scholarly_ingest(web, abstracts)

    ingest(_result(), "https://journal.example/p", _budget())

    assert web.calls == []
    assert abstracts.calls == ["https://journal.example/p"]


def test_repository_description_is_never_an_abstract() -> None:
    web, abstracts = _Recorder(), _Recorder()
    ingest = scholarly_ingest(web, abstracts)
    repo = _result(source_type=SourceType.CODE_REPOSITORY)

    ingest(repo, "https://github.com/a/b", _budget())

    assert web.calls == ["https://github.com/a/b"]
    assert abstracts.calls == []


def test_no_abstract_and_no_full_text_fetches_the_own_page_as_before() -> None:
    web, abstracts = _Recorder(fail=FetchError("timeout")), _Recorder()
    ingest = scholarly_ingest(web, abstracts)

    with pytest.raises(FetchError):
        ingest(_result(snippet=""), "https://journal.example/p", _budget())
    assert abstracts.calls == []


def test_abstract_is_stored_once_as_abstract_only_evidence(
    migrated_engine: Engine,
) -> None:
    ingest = make_abstract_ingest(migrated_engine, _FakeEmbedder())

    outcome = ingest(_result(), "https://journal.example/p", _budget())

    (evidence_id,) = outcome.evidence_ids
    with Session(migrated_engine) as db:
        row = db.get(EvidenceRow, evidence_id)
        assert row is not None
        assert row.extraction_method == ABSTRACT_METHOD
        assert row.content == "An abstract."
    with migrated_engine.begin() as conn:
        conn.execute(
            text("DELETE FROM persistent.evidence WHERE id = :i"), {"i": evidence_id}
        )


class _FakeEmbedder:
    dimension = EMBEDDING_DIMENSION

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [[0.0] * EMBEDDING_DIMENSION for _ in texts]


_RECORD_TEXT = "US dollar per euro. Latest 1 periods (unit: USD per EUR): 2026-11: 1.1"


def _record() -> SearchResult:
    return SearchResult(
        provider="ecb",
        title="US dollar per euro (European Central Bank)",
        url="https://data.ecb.europa.eu/data/datasets/EXR",
        origin="ecb:M.USD.EUR.SP00.A",
        source_type=SourceType.OFFICIAL_REPORT,
        published_on=None,
        snippet=_RECORD_TEXT,
        record_text=_RECORD_TEXT,
    )


def test_record_is_stored_without_fetching_its_page() -> None:
    web, stored = _Recorder(), _Recorder()
    ingest = scholarly_ingest(web, stored)

    ingest(_record(), "https://data.ecb.europa.eu/data/datasets/EXR", _budget())

    assert web.calls == []
    assert stored.calls == ["https://data.ecb.europa.eu/data/datasets/EXR"]


def test_record_is_stored_once_as_structured_record_evidence(
    migrated_engine: Engine,
) -> None:
    ingest = make_abstract_ingest(migrated_engine, _FakeEmbedder())
    record = _record()

    outcome = ingest(record, "https://data.ecb.europa.eu/data/datasets/EXR", _budget())

    (evidence_id,) = outcome.evidence_ids
    with Session(migrated_engine) as db:
        row = db.get(EvidenceRow, evidence_id)
        assert row is not None
        assert row.extraction_method == RECORD_METHOD
        assert row.content == _RECORD_TEXT
    with migrated_engine.begin() as conn:
        conn.execute(
            text("DELETE FROM persistent.evidence WHERE id = :i"), {"i": evidence_id}
        )


_FIXTURE = Path(__file__).parent.parent / "retrieval" / "fixtures" / "pubmed"


def _full_text_result() -> SearchResult:
    return SearchResult(
        provider="pubmed",
        title="Paper",
        url="https://pubmed.ncbi.nlm.nih.gov/1/",
        origin="https://doi.org/10.1/x",
        source_type=SourceType.PEER_REVIEWED_PAPER,
        published_on=date(2024, 1, 1),
        snippet="An abstract.",
        full_text_xml=(_FIXTURE / "pmc_PMC10238539.xml").read_bytes(),
    )


def test_jats_full_text_is_read_before_the_abstract_or_page() -> None:
    web, abstracts, jats = _Recorder(), _Recorder(), _Recorder()
    ingest = scholarly_ingest(web, abstracts, jats)

    ingest(_full_text_result(), "https://pubmed.ncbi.nlm.nih.gov/1/", _budget())

    assert web.calls == []
    assert abstracts.calls == []
    assert jats.calls == ["https://pubmed.ncbi.nlm.nih.gov/1/"]


def test_unreadable_jats_falls_back_to_the_abstract() -> None:
    web, abstracts = _Recorder(), _Recorder()
    jats = _Recorder(fail=IngestError("JATS body has no paragraphs"))
    ingest = scholarly_ingest(web, abstracts, jats)

    ingest(_full_text_result(), "https://pubmed.ncbi.nlm.nih.gov/1/", _budget())

    assert len(jats.calls) == 1
    assert abstracts.calls == ["https://pubmed.ncbi.nlm.nih.gov/1/"]


def test_jats_paragraphs_are_stored_as_jats_full_text_evidence(
    migrated_engine: Engine,
) -> None:
    ingest = make_jats_ingest(migrated_engine, _FakeEmbedder())

    outcome = ingest(
        _full_text_result(), "https://pubmed.ncbi.nlm.nih.gov/1/", _budget()
    )

    assert outcome.evidence_ids
    methods: set[str] = set()
    with Session(migrated_engine) as db:
        for evidence_id in outcome.evidence_ids:
            row = db.get(EvidenceRow, evidence_id)
            assert row is not None
            methods.add(row.extraction_method)
    assert methods == {JATS_METHOD}
    with migrated_engine.begin() as conn:
        for evidence_id in outcome.evidence_ids:
            conn.execute(
                text("DELETE FROM persistent.evidence WHERE id = :i"),
                {"i": evidence_id},
            )
