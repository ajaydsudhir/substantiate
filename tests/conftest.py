import os
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from pydantic import BaseModel
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from substantiate.agents.interfaces import WorkerRun, WorkerTask
from substantiate.agents.scout import Scout
from substantiate.api.composition import evidence_loader
from substantiate.api.recording import RecordedInvestigation
from substantiate.api.service import RunInvestigation
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Evidence, Location, Source, content_hash
from substantiate.domain.investigation import EvidenceBundle
from substantiate.llm.client import StructuredClient
from substantiate.llm.types import RawCompletion, Tier
from substantiate.orchestration.graph import build_graph
from substantiate.orchestration.run import (
    RunOutcome,
    StageSink,
    advance_investigation,
    start_investigation,
)
from substantiate.orchestration.state import InvestigationState
from substantiate.storage.engine import make_engine
from substantiate.storage.repositories import EvidenceRepository, SourceRepository
from substantiate.storage.session_repository import SessionRepository

ENV_VAR = "SUBSTANTIATE_TEST_DATABASE_URL"
REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def test_url() -> str:
    """Database for destructive tests.

    Skipped unless SUBSTANTIATE_TEST_DATABASE_URL is set. Refuses any database
    whose name lacks "test", so a development database is never reset.
    """
    url = os.environ.get(ENV_VAR)
    if not url:
        pytest.skip(f"{ENV_VAR} not set; start the test database to run these")
    name = make_engine(url).url.database or ""
    if "test" not in name.lower():
        pytest.exit(f"{ENV_VAR} must point at a database whose name contains 'test'")
    return url


@pytest.fixture
def fresh_engine(test_url: str) -> Iterator[Engine]:
    """Engine on a database reset to the state docker/01-init.sql creates."""
    engine = make_engine(test_url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS persistent CASCADE"))
        conn.execute(text("DROP SCHEMA IF EXISTS session CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS public.alembic_version"))
        conn.execute(text("CREATE SCHEMA persistent"))
        conn.execute(text("CREATE SCHEMA session"))
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    yield engine
    engine.dispose()


@pytest.fixture
def alembic_config(test_url: str) -> Config:
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "migrations"))
    # Escape % for configparser; the URL comes from the test environment.
    cfg.set_main_option("sqlalchemy.url", test_url.replace("%", "%%"))
    return cfg


@pytest.fixture
def migrated_engine(fresh_engine: Engine, alembic_config: Config) -> Engine:
    command.upgrade(alembic_config, "head")
    return fresh_engine


# Pipeline fixtures: real storage and graph, scripted model, stored evidence.
CHEAP = ("openai/gpt-6-luna",)
STRONG = ("openai/strong-model",)
TODAY = date(2026, 12, 1)
QUERY = "does tool X support JSON output"
INTERPRET = '{"query_type": "verification", "rationale": "checks a capability"}'
DECOMPOSE = (
    '{"questions": [{"question": "Tool X supports JSON output.", '
    '"claim_type": "capability"}]}'
)
SUPPORTS = '{"relationship_type": "supports", "explanation": "quoted part"}'
CONTRADICTS = '{"relationship_type": "contradicts", "explanation": "manual disagrees"}'
ADVISORY_YES = '{"answers_query": true, "reason": "the claim answers the query"}'
CANDIDATES = (
    '{"candidates": [{"text": "Tool X supports JSON output.", '
    '"passage_labels": ["P1"]}]}'
)
DRAFT = (
    '{"sentences": [{"text": "Tool X supports JSON output.", "claim_labels": ["C1"]}]}'
)
LIMITS = Limits(
    max_tokens=1_000_000,
    max_cost_usd=Decimal("10"),
    max_calls=500,
    max_seconds=1000.0,
)
PAPER = "Tool X returns JSON when asked."
MANUAL = "The Tool X manual lists a JSON output option."


class StoredWorker:
    """Returns fixed evidence ids that are already in the database."""

    def __init__(self, name: str, evidence_ids: tuple[UUID, ...]) -> None:
        self.name = name
        self._ids = evidence_ids

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        charged = budget.charge(Usage(calls=1, cost_usd=Decimal("0.01")))
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=self.name,
            evidence_ids=self._ids,
            rationale="search",
        )
        return WorkerRun(bundle=bundle, budget=charged)


def _store(engine: Engine, origin: str, content: str, page: int) -> UUID:
    source = Source(
        id=uuid4(),
        source_type=SourceType.PEER_REVIEWED_PAPER,
        origin=origin,
        published_on=date(2025, 3, 1),
    )
    evidence = Evidence(
        id=uuid4(),
        source_id=source.id,
        content=content,
        modality=Modality.TEXT,
        location=Location(page=page, section="Results"),
        extraction_method="docling",
        content_hash=content_hash(content),
    )
    with Session(engine) as db:
        SourceRepository(db).get_or_add(source)
        stored, _ = EvidenceRepository(db).get_or_add(evidence)
        db.commit()
    return stored.id


class SchemaReplies:
    """Replies by schema name. The model-call order can change without breaking a test;
    ScriptedCompleter, which replays in order, would need the order to stay fixed."""

    def __init__(self, replies: dict[str, str]) -> None:
        self._replies = replies

    def complete(
        self,
        *,
        model: str,
        prompt: str,
        schema: type[BaseModel],
        max_output_tokens: int,
        images: Sequence[bytes] = (),
    ) -> RawCompletion:
        name = schema.__name__
        if name not in self._replies:
            raise AssertionError(f"no scripted reply for {name}")
        return RawCompletion(text=self._replies[name], usage=Usage(tokens=10))


class ConflictReplies(SchemaReplies):
    """As SchemaReplies, but the manual's passage contradicts the claim (a conflict)."""

    def complete(
        self,
        *,
        model: str,
        prompt: str,
        schema: type[BaseModel],
        max_output_tokens: int,
        images: Sequence[bytes] = (),
    ) -> RawCompletion:
        if schema.__name__ == "RelationshipVerdict" and MANUAL in prompt:
            return RawCompletion(text=CONTRADICTS, usage=Usage(tokens=10))
        return super().complete(
            model=model,
            prompt=prompt,
            schema=schema,
            max_output_tokens=max_output_tokens,
            images=images,
        )


def _runner(
    engine: Engine, ids: Sequence[UUID], *, conflict: bool = False
) -> RunInvestigation:
    def run(
        investigation_id: UUID,
        session_id: UUID,
        query: str,
        on_stage: StageSink,
        source: str = "all",
        *,
        review: bool = False,
        review_before_answer: bool = False,
        resume: InvestigationState | None = None,
        cancelled: Callable[[], bool] | None = None,
        keys: Mapping[str, str] | None = None,
    ) -> RunOutcome:
        replies = ConflictReplies if conflict else SchemaReplies
        client = StructuredClient(
            completer=replies(
                {
                    "QueryInterpretation": INTERPRET,
                    "Decomposition": DECOMPOSE,
                    "RelationshipVerdict": SUPPORTS,
                    "CandidateSet": CANDIDATES,
                    "AdvisoryCheck": ADVISORY_YES,
                    "DraftBody": DRAFT,
                }
            ),
            models={Tier.CHEAP: CHEAP, Tier.STRONG: STRONG},
            max_attempts=1,
        )
        with Session(engine) as db:
            prior = SessionRepository(db).prior_verdicts(session_id)
        graph = build_graph(
            client=client,
            workers={
                "scout": Scout(
                    {
                        "web": StoredWorker("web", (ids[0],)),
                        "scholarly": StoredWorker("scholarly", (ids[1],)),
                    }
                ),
                "reader": StoredWorker("reader", ()),
            },
            load=evidence_loader(engine),
            today=lambda: TODAY,
            prior=prior,
        )
        if resume is not None:
            return advance_investigation(
                resume,
                iteration_limit=3,
                graph=graph,
                on_stage=on_stage,
                cancelled=cancelled,
            )
        return start_investigation(
            query,
            session_id=session_id,
            investigation_id=investigation_id,
            limits=LIMITS,
            iteration_limit=3,
            graph=graph,
            on_stage=on_stage,
            cancelled=cancelled,
            review=review,
            review_before_answer=review_before_answer,
        )

    return run


@pytest.fixture
def stored_pipeline() -> SimpleNamespace:
    return SimpleNamespace(store=_store, runner=_runner)


@pytest.fixture
def stored(
    migrated_engine: Engine, stored_pipeline: SimpleNamespace
) -> tuple[UUID, UUID]:
    paper = stored_pipeline.store(migrated_engine, "doi:10.1000/tool-x-paper", PAPER, 3)
    manual = stored_pipeline.store(
        migrated_engine, "doi:10.1000/tool-x-docs", MANUAL, 7
    )
    return paper, manual


@pytest.fixture
def recorded(
    migrated_engine: Engine, stored: tuple[UUID, UUID], stored_pipeline: SimpleNamespace
) -> RecordedInvestigation:
    """A real finished run of the tool X question, snapshotted through the read port
    (step 266). The model is scripted and the evidence stored, so nothing is paid."""
    from fastapi.testclient import TestClient

    from substantiate.api import recording
    from substantiate.api.app import create_app
    from substantiate.api.investigations import SESSION_HEADER
    from substantiate.api.read_port import SqlReadStore

    question = "does tool X support JSON output"
    app = create_app(
        migrated_engine, runner=stored_pipeline.runner(migrated_engine, stored)
    )
    with TestClient(app) as client:
        session_id = client.post("/v1/sessions").json()["id"]
        asked = client.post(f"/v1/sessions/{session_id}/ask", json={"query": question})
        assert asked.status_code == 202
        investigation_id = asked.json()["investigation_id"]
        with client.stream(
            "GET",
            f"/v1/investigations/{investigation_id}/events",
            headers={SESSION_HEADER: session_id},
        ) as stream:
            assert "event: done" in stream.read().decode()
    with SqlReadStore(migrated_engine).open() as port:
        return recording.write_recording(port, UUID(investigation_id))
