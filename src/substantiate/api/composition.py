"""Production wiring: real models, search providers and storage behind the API.

Nothing here touches the network at import time or at startup. Provider objects
are built per investigation, so each run has its own credit caps. A missing search
key does not stop the app: the search reports a gap and the answer says so.
"""

from collections.abc import Sequence
from datetime import date
from functools import cache
from uuid import UUID

import httpx
from fastapi import FastAPI
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.agents.interfaces import Bounds, Worker
from substantiate.agents.multimodal import MultimodalWorker
from substantiate.agents.scholarly import scholarly_worker
from substantiate.agents.web import web_worker
from substantiate.agents.web_ingest import make_web_ingest
from substantiate.api.app import create_app
from substantiate.api.service import RunInvestigation
from substantiate.domain.budget import Limits
from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Evidence
from substantiate.ingestion.addresses import public_only
from substantiate.ingestion.embedding import Embedder
from substantiate.ingestion.fetcher import Fetcher
from substantiate.ingestion.page_store import PageStore
from substantiate.llm.client import StructuredClient
from substantiate.llm.litellm_completer import LiteLLMCompleter
from substantiate.llm.retry import RetryingCompleter
from substantiate.llm.tiers import demo_tier_models, load_tier_models
from substantiate.orchestration.graph import build_graph
from substantiate.orchestration.run import (
    InvestigationResult,
    StageSink,
    run_investigation,
)
from substantiate.orchestration.state import SourceFacts
from substantiate.orchestration.work import EvidenceLoader
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.arxiv import ArxivProvider
from substantiate.retrieval.providers.base import CreditCap, ProviderError
from substantiate.retrieval.providers.crossref import CrossrefProvider
from substantiate.retrieval.providers.openalex import OpenAlexProvider
from substantiate.retrieval.providers.registry import ProviderEntry, ProviderRegistry
from substantiate.retrieval.providers.tavily import TavilyProvider
from substantiate.settings import Settings
from substantiate.storage.engine import make_engine
from substantiate.storage.orm import SourceRow
from substantiate.storage.repositories import EvidenceRepository
from substantiate.storage.session_repository import SessionRepository

# Per-investigation credit cap for OpenAlex. It has no credit price; the cap bounds
# how many calls one question can make.
OPENALEX_CALL_CAP = 50.0
HTTP_TIMEOUT_SECONDS = 30.0
MAX_STEPS = 8
MAX_CALLS = 4


class _MissingSearchKey:
    """Stands in for Tavily when no key is set. Each search reports that as a gap."""

    name = "tavily"

    def search(self, query: str) -> list[SearchResult]:
        raise ProviderError("TAVILY_API_KEY is not set")


@cache
def _embedder(device: str) -> Embedder:
    # Imported here: the ml group (torch, sentence-transformers) is optional at import.
    from substantiate.ingestion.embedding import SentenceTransformerEmbedder

    return SentenceTransformerEmbedder(device=device)


def _workers(
    *,
    settings: Settings,
    http: httpx.Client,
    llm: StructuredClient,
    engine: Engine,
) -> dict[str, Worker]:
    fetcher = Fetcher(http, check_url=public_only)
    ingest = make_web_ingest(
        engine=engine,
        fetcher=fetcher,
        embedder=_embedder(settings.embedding_device),
    )
    if settings.tavily_api_key is not None:
        search = TavilyProvider(
            http,
            api_key=settings.tavily_api_key.get_secret_value(),
            cap=CreditCap(settings.tavily_credit_cap),
        )
    else:
        search = _MissingSearchKey()
    registry = ProviderRegistry(
        [
            ProviderEntry(ArxivProvider(http)),
            ProviderEntry(OpenAlexProvider(http, cap=CreditCap(OPENALEX_CALL_CAP))),
            ProviderEntry(CrossrefProvider(http)),
        ]
    )
    bounds = Bounds(max_steps=MAX_STEPS, max_calls=MAX_CALLS)
    return {
        "web": web_worker(search=search, ingest=ingest, bounds=bounds),
        "scholarly": scholarly_worker(registry=registry, ingest=ingest, bounds=bounds),
        "multimodal": MultimodalWorker(llm, bounds=Bounds(max_steps=6, max_calls=3)),
    }


def evidence_loader(engine: Engine) -> EvidenceLoader:
    def load(ids: Sequence[UUID]) -> dict[UUID, tuple[Evidence, SourceFacts]]:
        if not ids:
            return {}
        found: dict[UUID, tuple[Evidence, SourceFacts]] = {}
        with Session(engine) as db:
            evidence_repo = EvidenceRepository(db)
            for evidence_id in ids:
                evidence = evidence_repo.get(evidence_id)
                if evidence is None:
                    continue
                row = db.get(SourceRow, evidence.source_id)
                if row is None:
                    continue
                found[evidence_id] = (
                    evidence,
                    SourceFacts(
                        origin=row.origin,
                        source_type=SourceType(row.source_type),
                        modality=Modality(evidence.modality),
                        published_on=row.published_on,
                    ),
                )
        return found

    return load


def build_run_investigation(settings: Settings, engine: Engine) -> RunInvestigation:
    """The runner the API uses. Each call builds a graph for that session's history."""
    models = load_tier_models()
    if settings.demo_mode:
        models = demo_tier_models(models)
    llm = StructuredClient(
        completer=RetryingCompleter(LiteLLMCompleter()),
        models=models,
        max_output_tokens=2048,
    )
    limits = Limits(
        max_tokens=2_000_000,
        max_cost_usd=settings.investigation_cost_cap_usd,
        max_calls=200,
        max_seconds=900.0,
    )
    load = evidence_loader(engine)

    def run(
        investigation_id: UUID,
        session_id: UUID,
        query: str,
        on_stage: StageSink,
    ) -> InvestigationResult:
        with Session(engine) as db:
            prior = SessionRepository(db).prior_verdicts(session_id)
        http = httpx.Client(timeout=HTTP_TIMEOUT_SECONDS, follow_redirects=False)
        try:
            graph = build_graph(
                client=llm,
                workers=_workers(settings=settings, http=http, llm=llm, engine=engine),
                load=load,
                today=date.today,
                prior=prior,
            )
            return run_investigation(
                query,
                session_id=session_id,
                investigation_id=investigation_id,
                limits=limits,
                iteration_limit=settings.investigation_iterations,
                graph=graph,
                on_stage=on_stage,
            )
        finally:
            http.close()

    return run


def production_app() -> FastAPI:
    """Factory for `uvicorn substantiate.api.composition:production_app --factory`."""
    settings = Settings()
    keys = settings.key_set()
    if not keys:
        # The API spends money. It must not start open.
        raise RuntimeError(
            "API_KEYS is not set. Add at least one key to .env. "
            "See docs/development.md."
        )
    engine = make_engine(settings.database_url)
    return create_app(
        engine,
        runner=build_run_investigation(settings, engine),
        page_store=PageStore(settings.page_store_dir),
        api_keys=keys,
        cors_origins=settings.origin_list(),
        max_body_bytes=settings.max_body_bytes,
        rate_limit_per_minute=settings.rate_limit_per_minute,
        investigation_cost_cap_usd=settings.investigation_cost_cap_usd,
        daily_cost_cap_usd=settings.daily_cost_cap_usd,
        kill_switch=settings.kill_switch,
    )
