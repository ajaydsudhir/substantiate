"""Production wiring: real models, search providers and storage behind the API.

Nothing here touches the network at import time or at startup. Provider objects
are built per investigation, so each run has its own credit caps. A missing search
key does not stop the app: the search reports a gap and the answer says so.
"""

import os
from collections.abc import Callable, Mapping, Sequence
from datetime import date
from decimal import Decimal
from functools import cache
from typing import TYPE_CHECKING
from uuid import UUID

import httpx
import structlog
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import Engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from substantiate.agents.domain_route import DomainRoute
from substantiate.agents.github_tools import GitHubReleaseAndDocsLookup
from substantiate.agents.interfaces import Bounds, Worker
from substantiate.agents.knowledge_base import KnowledgeFirstWorker
from substantiate.agents.reader import VisualReader
from substantiate.agents.scholarly import (
    make_abstract_ingest,
    make_jats_ingest,
    scholarly_ingest,
    scholarly_worker,
)
from substantiate.agents.scout import Scout
from substantiate.agents.visual_sources import stored_visual_candidates
from substantiate.agents.web import web_worker
from substantiate.agents.web_images import PNG_TYPE, WebImages, make_image_ingest
from substantiate.agents.web_ingest import PdfReader, make_web_ingest
from substantiate.api.app import KeyCheck, create_app
from substantiate.api.replay import ReplaySettings, ReplayStore
from substantiate.api.service import RunInvestigation
from substantiate.api.web_search import select_web_search
from substantiate.domain.budget import Limits
from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Evidence
from substantiate.ingestion.addresses import public_only
from substantiate.ingestion.blob_cipher import load_key
from substantiate.ingestion.fetcher import Fetcher
from substantiate.ingestion.page_store import PageStore, PageStoreError
from substantiate.ingestion.parsers.catalog import upload_registry
from substantiate.llm.client import StructuredClient
from substantiate.llm.durable import CallStore, DurableCompleter
from substantiate.llm.keys import (
    MissingKeyError,
    configured_providers,
    missing_base_keys,
    usable_tiers,
)
from substantiate.llm.litellm_completer import LiteLLMCompleter
from substantiate.llm.retry import RetryingCompleter
from substantiate.llm.tiers import load_tier_models, low_cost_tier_models
from substantiate.llm.types import Completer
from substantiate.orchestration.ablation import FULL, GITHUB_FOLLOW_UP, LOW_COST
from substantiate.orchestration.checkpoint import PostgresCheckpointSaver
from substantiate.orchestration.graph import build_graph
from substantiate.orchestration.run import (
    RunOutcome,
    StageSink,
    advance_investigation,
    start_investigation,
)
from substantiate.orchestration.state import InvestigationState, SourceFacts
from substantiate.orchestration.work import EvidenceLoader
from substantiate.retrieval.dense import DenseRetriever, QueryEmbedder
from substantiate.retrieval.filters import Filters
from substantiate.retrieval.hybrid import HybridConfig, HybridRetriever
from substantiate.retrieval.interfaces import (
    Hit,
    Reranker,
    SearchProvider,
)
from substantiate.retrieval.keyword import Bm25Retriever, IndexedEvidence
from substantiate.retrieval.providers.alpha_vantage import AlphaVantageProvider
from substantiate.retrieval.providers.arxiv import ArxivProvider
from substantiate.retrieval.providers.base import CreditCap
from substantiate.retrieval.providers.bls import BlsProvider
from substantiate.retrieval.providers.census import CensusProvider
from substantiate.retrieval.providers.courtlistener import CourtListenerProvider
from substantiate.retrieval.providers.crates import CratesProvider
from substantiate.retrieval.providers.crossref import CrossrefProvider
from substantiate.retrieval.providers.ecb import EcbProvider
from substantiate.retrieval.providers.ecfr import EcfrProvider
from substantiate.retrieval.providers.epo_ops import EpoOpsProvider
from substantiate.retrieval.providers.eric import EricProvider
from substantiate.retrieval.providers.eurlex import EurLexProvider
from substantiate.retrieval.providers.eurostat import EurostatProvider
from substantiate.retrieval.providers.fmp import FmpProvider
from substantiate.retrieval.providers.football_data import FootballDataProvider
from substantiate.retrieval.providers.fred import FredProvider
from substantiate.retrieval.providers.gdelt import GdeltProvider
from substantiate.retrieval.providers.github import GitHubProvider
from substantiate.retrieval.providers.govinfo import GovInfoProvider
from substantiate.retrieval.providers.hf_datasets import HuggingFaceProvider
from substantiate.retrieval.providers.kaggle import KaggleProvider
from substantiate.retrieval.providers.medlineplus import MedlinePlusProvider
from substantiate.retrieval.providers.mlb_stats import MlbStatsProvider
from substantiate.retrieval.providers.nba_balldontlie import BalldontlieNbaProvider
from substantiate.retrieval.providers.noaa_cdo import NoaaCdoProvider
from substantiate.retrieval.providers.nominatim import NominatimProvider
from substantiate.retrieval.providers.npm import NpmProvider
from substantiate.retrieval.providers.openalex import OpenAlexProvider
from substantiate.retrieval.providers.openfda import OpenFdaProvider
from substantiate.retrieval.providers.openstax import OpenStaxProvider
from substantiate.retrieval.providers.patentsview import PatentsViewProvider
from substantiate.retrieval.providers.polygon import PolygonProvider
from substantiate.retrieval.providers.pubmed import PubMedProvider
from substantiate.retrieval.providers.pypi import PyPIProvider
from substantiate.retrieval.providers.registry import ProviderEntry, ProviderRegistry
from substantiate.retrieval.providers.rxnav import RxNavProvider
from substantiate.retrieval.providers.sec_edgar import SecEdgarProvider
from substantiate.retrieval.providers.semantic_scholar import SemanticScholarProvider
from substantiate.retrieval.providers.stackexchange import StackExchangeProvider
from substantiate.retrieval.providers.urban_education import UrbanEducationProvider
from substantiate.retrieval.providers.usgs import UsgsQuakeProvider
from substantiate.retrieval.providers.who_gho import WhoGhoProvider
from substantiate.retrieval.providers.wikidata import WikidataProvider
from substantiate.retrieval.providers.wikipedia import WikipediaProvider
from substantiate.retrieval.providers.worldbank import WorldBankProvider
from substantiate.retrieval.providers.zenodo import ZenodoProvider
from substantiate.settings import Settings
from substantiate.sources.descriptor import Domain
from substantiate.sources.registry import configured_variables
from substantiate.storage.call_cache import CallCache
from substantiate.storage.engine import make_engine
from substantiate.storage.orm import (
    EMBEDDING_DIMENSION,
    EvidenceRow,
    SourceRow,
    evidence_visible_to,
)
from substantiate.storage.repositories import EvidenceRepository
from substantiate.storage.session_repository import SessionRepository
from substantiate.verification.relationship import SupportJudge

# Per-investigation credit cap for OpenAlex. It has no credit price; the cap bounds
# how many calls one question can make.
OPENALEX_CALL_CAP = 50.0
HTTP_TIMEOUT_SECONDS = 30.0
MAX_STEPS = 8
MAX_CALLS = 4
# Scholarly searches also ingest a repository's release and up to five docs files
# (one search, five results, one lookup, release and docs), so it needs more calls.
SCHOLARLY_MAX_STEPS = 20
SCHOLARLY_MAX_CALLS = 12
# The visual worker: one web search, then at most this many reads of images in total.
VISUAL_MAX_STEPS = 8
VISUAL_MAX_CALLS = 5
STORED_VISUAL_K = 2
WEB_IMAGE_LIMIT = 2
MAX_IMAGE_BYTES = 5_000_000
# Knowledge-base-first lookup: two stored passages must support a claim before the
# live web search is skipped. Verification needs two independent sources, so one
# passage could never make a strong answer.
KNOWLEDGE_NEED = 2
# Stored candidates pooled into verification. Ten, not five: the top five for a claim
# were all blog and glossary pages, so the seeded Wikipedia passages ranked 8th and
# never reached the verifier. Ten fits the per-claim round cap (see the test).
KNOWLEDGE_K = 10

log = structlog.get_logger()


if TYPE_CHECKING:
    from substantiate.ingestion.embedding import SentenceTransformerEmbedder


def _scholarly_registry(
    settings: Settings, http: httpx.Client, github: GitHubProvider
) -> ProviderRegistry:
    s2_key = settings.semantic_scholar_api_key
    ncbi_key = settings.ncbi_api_key
    return ProviderRegistry(
        [
            ProviderEntry(ArxivProvider(http)),
            ProviderEntry(OpenAlexProvider(http, cap=CreditCap(OPENALEX_CALL_CAP))),
            ProviderEntry(
                CrossrefProvider(
                    http, mailto=(settings.crossref_mailto or "").strip() or None
                )
            ),
            ProviderEntry(
                PubMedProvider(
                    http,
                    api_key=None if ncbi_key is None else ncbi_key.get_secret_value(),
                )
            ),
            ProviderEntry(
                SemanticScholarProvider(
                    http,
                    api_key=None if s2_key is None else s2_key.get_secret_value(),
                )
            ),
            ProviderEntry(github),
        ]
    )


class _LazyEmbedder:
    """The embedding model, loaded on first use.

    Building the app must not load torch or the 0.6B model: health, the auth gate
    and the chat page need neither. The first embed call loads it, and a failed load
    raises there, so the run fails with the error instead of the API failing to start.
    """

    dimension = EMBEDDING_DIMENSION

    def __init__(self, device: str) -> None:
        self._device = device
        self._model: SentenceTransformerEmbedder | None = None

    def _loaded(self) -> SentenceTransformerEmbedder:
        if self._model is None:
            # Imported here: the ml group (torch, sentence-transformers) is optional.
            from substantiate.ingestion.embedding import SentenceTransformerEmbedder

            self._model = SentenceTransformerEmbedder(device=self._device)
        return self._model

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return self._loaded().embed(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._loaded().embed_query(text)


@cache
def _embedder(device: str) -> _LazyEmbedder:
    return _LazyEmbedder(device)


def _web_pdf_reader(store: PageStore) -> PdfReader | None:
    """The reader for PDFs found on the web, or None when the ml group is not installed
    (web PDFs are then refused as a gap, and HTML still works)."""
    try:
        # Imported here: the ml group (docling) is optional.
        from substantiate.ingestion.parsers.pdf_document import StoredPdfReader
    except ImportError:
        return None
    return StoredPdfReader(store)


def _census_key(settings: Settings) -> str | None:
    key = settings.census_api_key
    return (
        None
        if key is None or not key.get_secret_value().strip()
        else key.get_secret_value()
    )


def _secret(value: SecretStr | None) -> str | None:
    return (
        None
        if value is None or not value.get_secret_value().strip()
        else value.get_secret_value()
    )


def _noaa_token(settings: Settings) -> str | None:
    token = settings.noaa_cdo_token
    return (
        None
        if token is None or not token.get_secret_value().strip()
        else token.get_secret_value()
    )


def _bls_key(settings: Settings) -> str | None:
    key = settings.bls_registration_key
    return (
        None
        if key is None or not key.get_secret_value().strip()
        else key.get_secret_value()
    )


def _domain_providers(
    settings: Settings, http: httpx.Client
) -> list[tuple[Domain, SearchProvider]]:
    """Add-on providers whose credential is set. Descriptors: sources/catalog.py.

    Keyless official statistics are always on: they need no credential.
    """
    fda_key = settings.openfda_api_key
    providers: list[tuple[Domain, SearchProvider]] = [
        (Domain.GOVERNMENT, WorldBankProvider(http)),
        (Domain.FINANCE, EcbProvider(http)),
        (Domain.GOVERNMENT, EurostatProvider(http)),
        (
            Domain.HEALTHCARE,
            OpenFdaProvider(
                http, api_key=None if fda_key is None else fda_key.get_secret_value()
            ),
        ),
        (Domain.HEALTHCARE, RxNavProvider(http)),
        (Domain.HEALTHCARE, MedlinePlusProvider(http)),
        (Domain.GOVERNMENT, WhoGhoProvider(http)),
        (Domain.LAW, EcfrProvider(http)),
        (Domain.LAW, EurLexProvider(http)),
        (Domain.CODE, NpmProvider(http)),
        (Domain.CODE, PyPIProvider(http)),
        (Domain.CODE, CratesProvider(http)),
        (Domain.ENVIRONMENT, UsgsQuakeProvider(http)),
        (Domain.EDUCATION, EricProvider(http)),
        (Domain.EDUCATION, UrbanEducationProvider(http)),
        (Domain.EDUCATION, OpenStaxProvider(http)),
        (Domain.SPORTS, MlbStatsProvider(http)),
        (Domain.GOVERNMENT, BlsProvider(http, registration_key=_bls_key(settings))),
        (
            Domain.DATASETS,
            HuggingFaceProvider(http, token=_secret(settings.hf_token)),
        ),
        (
            Domain.DATASETS,
            ZenodoProvider(http, token=_secret(settings.zenodo_token)),
        ),
        (Domain.NEWS, GdeltProvider(http)),
        (Domain.WEB, WikipediaProvider(http)),
        (Domain.WEB, WikidataProvider(http)),
        (
            Domain.CODE,
            StackExchangeProvider(http, key=_secret(settings.stackexchange_api_key)),
        ),
    ]
    census_key = _census_key(settings)
    if census_key:
        providers.append((Domain.GOVERNMENT, CensusProvider(http, api_key=census_key)))
    football_key = _secret(settings.football_data_api_key)
    if football_key:
        providers.append(
            (Domain.SPORTS, FootballDataProvider(http, token=football_key))
        )
    epo_key = _secret(settings.epo_consumer_key)
    epo_secret = _secret(settings.epo_consumer_secret)
    if epo_key and epo_secret:
        providers.append(
            (
                Domain.PATENTS,
                EpoOpsProvider(http, consumer_key=epo_key, consumer_secret=epo_secret),
            )
        )
    patentsview_key = _secret(settings.patentsview_api_key)
    if patentsview_key:
        providers.append(
            (Domain.PATENTS, PatentsViewProvider(http, api_key=patentsview_key))
        )
    balldontlie_key = _secret(settings.balldontlie_api_key)
    if balldontlie_key:
        providers.append(
            (Domain.SPORTS, BalldontlieNbaProvider(http, api_key=balldontlie_key))
        )
    noaa_token = _noaa_token(settings)
    if noaa_token:
        providers.append((Domain.ENVIRONMENT, NoaaCdoProvider(http, token=noaa_token)))
    if settings.sec_user_agent.strip():
        sec = SecEdgarProvider(http, user_agent=settings.sec_user_agent)
        providers.append((Domain.FINANCE, sec))
    govinfo_key = settings.govinfo_api_key
    if govinfo_key is not None and govinfo_key.get_secret_value().strip():
        providers.append(
            (Domain.LAW, GovInfoProvider(http, api_key=govinfo_key.get_secret_value()))
        )
    token = settings.courtlistener_token
    if token is not None and token.get_secret_value().strip():
        cl = CourtListenerProvider(http, token=token.get_secret_value())
        providers.append((Domain.LAW, cl))
    if (
        settings.fred_api_key is not None
        and settings.fred_api_key.get_secret_value().strip()
    ):
        fred = FredProvider(http, api_key=settings.fred_api_key.get_secret_value())
        providers.append((Domain.FINANCE, fred))
    market: tuple[tuple[SecretStr | None, Callable[..., SearchProvider]], ...] = (
        (settings.alpha_vantage_api_key, AlphaVantageProvider),
        (settings.polygon_api_key, PolygonProvider),
        (settings.fmp_api_key, FmpProvider),
    )
    for secret, make in market:
        if secret is not None and secret.get_secret_value().strip():
            provider = make(http, api_key=secret.get_secret_value())
            providers.append((Domain.FINANCE, provider))
    kaggle_key = _secret(settings.kaggle_key)
    if kaggle_key and settings.kaggle_username.strip():
        kaggle = KaggleProvider(
            http, username=settings.kaggle_username.strip(), key=kaggle_key
        )
        providers.append((Domain.DATASETS, kaggle))
    if settings.nominatim_contact.strip():
        geocoder = NominatimProvider(http, contact=settings.nominatim_contact)
        providers.append((Domain.WEB, geocoder))
    return providers


def _workers(
    *,
    settings: Settings,
    http: httpx.Client,
    llm: StructuredClient,
    engine: Engine,
    store: PageStore,
    tavily_key: str | None = None,
    search_cache: CallStore | None = None,
    scope: UUID | None = None,
) -> dict[str, Worker]:
    fetcher = Fetcher(http, check_url=public_only)
    embedder = _embedder(settings.embedding_device)
    ingest = make_web_ingest(
        engine=engine,
        fetcher=fetcher,
        embedder=embedder,
        llm=llm,
        pdf=_web_pdf_reader(store),
        snapshots=store,
    )
    # A key in the request (for that run only) takes precedence over .env.
    if tavily_key is None and settings.tavily_api_key is not None:
        tavily_key = settings.tavily_api_key.get_secret_value()
    search = select_web_search(
        http,
        tavily_key=tavily_key,
        brave_key=_secret(settings.brave_api_key),
        exa_key=_secret(settings.exa_api_key),
        credit_cap=settings.tavily_credit_cap,
        search_cache=search_cache,
    )
    github = GitHubProvider(
        http,
        token=(
            settings.github_token.get_secret_value()
            if settings.github_token is not None
            else None
        ),
    )
    registry = _scholarly_registry(settings, http, github)
    scholarly_fetch = scholarly_ingest(
        ingest,
        make_abstract_ingest(engine, embedder),
        make_jats_ingest(engine, embedder),
    )
    bounds = Bounds(max_steps=MAX_STEPS, max_calls=MAX_CALLS)
    # Images are fetched under the same robots, rate and address rules as pages,
    # but only PNG is accepted and each image is size-limited.
    image_fetcher = Fetcher(
        http,
        check_url=public_only,
        allowed_types=(PNG_TYPE,),
        max_bytes=MAX_IMAGE_BYTES,
    )
    web_images = WebImages(
        search=search,
        fetcher=image_fetcher,
        ingest=make_image_ingest(engine=engine, store=store, embedder=embedder),
        limit=WEB_IMAGE_LIMIT,
    )
    live_web = web_worker(search=search, ingest=ingest, bounds=bounds)
    reranker = _lazy_reranker() if settings.reranker_enabled else None
    stored = _StoredHybrid(engine, embedder, reranker, scope)
    routes: dict[str, Worker] = {
        "web": KnowledgeFirstWorker(
            retriever=stored,
            judge=SupportJudge(client=llm),
            live=live_web,
            need=KNOWLEDGE_NEED,
            k=KNOWLEDGE_K,
        ),
        "scholarly": scholarly_worker(
            registry=registry,
            ingest=scholarly_fetch,
            bounds=Bounds(max_steps=SCHOLARLY_MAX_STEPS, max_calls=SCHOLARLY_MAX_CALLS),
            lookups=(GitHubReleaseAndDocsLookup(github),),
        ),
    }
    # The domain route exists only when an add-on source has its credential (ADR
    # 0029). Without one, the Scout keeps its two routes and their budget split.
    domain_providers = _domain_providers(settings, http)
    if domain_providers:
        routes["domain"] = DomainRoute(
            domain_providers,
            ingest=scholarly_fetch,
            bounds=Bounds(max_steps=SCHOLARLY_MAX_STEPS, max_calls=SCHOLARLY_MAX_CALLS),
            client=llm,
        )
    return {
        "scout": Scout(routes),
        "reader": VisualReader(
            llm,
            bounds=Bounds(max_steps=VISUAL_MAX_STEPS, max_calls=VISUAL_MAX_CALLS),
            web=web_images,
        ),
        # The GitHub-only search for a follow-up run (see `run`).
        "github-scholarly": scholarly_worker(
            registry=ProviderRegistry([ProviderEntry(github)]),
            ingest=scholarly_fetch,
            bounds=Bounds(max_steps=SCHOLARLY_MAX_STEPS, max_calls=SCHOLARLY_MAX_CALLS),
            lookups=(GitHubReleaseAndDocsLookup(github),),
        ),
    }


class _LazyCrossEncoder:
    """The cross-encoder, loaded on first use, on CPU.

    The GPU is shared with the local model and the embedder (ADR 0004), so the
    cross-encoder cannot always load there. It reads at most 30 pairs per lookup,
    which is fast enough on CPU. If it still fails, the lookup keeps the fused
    order: a missing reranker must not drop the claim's stored evidence.
    """

    name = "cross-encoder"

    def __init__(self) -> None:
        self._reranker: Reranker | None = None
        self._failed = False

    def rerank(self, query: str, candidates: Sequence[Hit], k: int) -> list[Hit]:
        if self._failed:
            return list(candidates)[:k]
        try:
            if self._reranker is None:
                # Imported here: the ml group (torch) is optional.
                from substantiate.retrieval.rerank import (
                    CrossEncoderScorer,
                    ScoringReranker,
                )

                self._reranker = ScoringReranker(CrossEncoderScorer(device="cpu"))
            return self._reranker.rerank(query, candidates, k)
        except Exception as error:
            self._failed = True
            log.warning("reranker_unavailable", error_type=type(error).__name__)
            return list(candidates)[:k]


@cache
def _lazy_reranker() -> _LazyCrossEncoder:
    return _LazyCrossEncoder()


class _StoredHybrid:
    """Keyword (BM25) and dense search over the stored evidence, fused by rank.

    Dense alone ranked generic blog passages above the seeded Wikipedia passages
    that use the claim's own terms. Keyword search finds those terms, and RRF
    keeps both signals. The cross-encoder then reads the query with each fused
    candidate, and its order is the one used when one is given.
    """

    name = "hybrid"

    def __init__(
        self,
        engine: Engine,
        embedder: QueryEmbedder,
        reranker: Reranker | None = None,
        scope: UUID | None = None,
    ) -> None:
        # `scope`: the asking session. Its uploads are searched with the global ones.
        self._scope = scope
        self._engine = engine
        self._embedder = embedder
        self._reranker = reranker

    def retrieve(self, query: str, filters: Filters, k: int) -> list[Hit]:
        with Session(self._engine) as db:
            # The BM25 index is built from the stored text on each call, so new
            # evidence is searchable at once. Fine at current corpus size; a
            # persistent index is the next step if the store grows.
            items = [
                IndexedEvidence(
                    evidence_id=row.id,
                    content=row.content,
                    source_type=SourceType(row.source_type),
                    published_on=row.published_on,
                    modality=Modality(row.modality),
                )
                for row in db.execute(
                    select(
                        EvidenceRow.id,
                        EvidenceRow.content,
                        EvidenceRow.modality,
                        SourceRow.source_type,
                        SourceRow.published_on,
                    )
                    .join(SourceRow, SourceRow.id == EvidenceRow.source_id)
                    .where(evidence_visible_to(self._scope))
                )
            ]
            retriever = HybridRetriever(
                config=HybridConfig(use_rerank=self._reranker is not None),
                keyword=Bm25Retriever(items),
                dense=DenseRetriever(db, self._embedder, self._scope),
                reranker=self._reranker,
            )
            return retriever.retrieve(query, filters, k)


def _dense_hits(
    engine: Engine,
    embedder: QueryEmbedder,
    query: str,
    filters: Filters,
    k: int,
    scope: UUID | None = None,
) -> list[Hit]:
    with Session(engine) as db:
        return DenseRetriever(db, embedder, scope).retrieve(query, filters, k)


def _image_of(engine: Engine, store: PageStore, evidence_id: UUID) -> bytes | None:
    """PNG bytes of the image that shows a stored evidence item, or None."""
    with Session(engine) as db:
        evidence = EvidenceRepository(db).get(evidence_id)
    if evidence is None or evidence.location.image_path is None:
        return None
    try:
        return store.resolve(evidence.location.image_path).read_bytes()
    except OSError, PageStoreError:
        return None


def _visible(evidence_id: UUID, scope: UUID | None, db: Session) -> bool:
    found = db.scalar(
        select(EvidenceRow.id).where(
            EvidenceRow.id == evidence_id, evidence_visible_to(scope)
        )
    )
    return found is not None


def evidence_loader(engine: Engine, scope: UUID | None = None) -> EvidenceLoader:
    """Loads evidence by id for one scope. Another session's upload is not found."""

    def load(ids: Sequence[UUID]) -> dict[UUID, tuple[Evidence, SourceFacts]]:
        if not ids:
            return {}
        found: dict[UUID, tuple[Evidence, SourceFacts]] = {}
        with Session(engine) as db:
            evidence_repo = EvidenceRepository(db)
            for evidence_id in ids:
                evidence = evidence_repo.get(evidence_id)
                if evidence is None or not _visible(evidence_id, scope, db):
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


def run_cap_usd(settings: Settings, *, low_cost: bool) -> Decimal:
    """The spending cap for one question. Low-cost mode never raises the normal cap."""
    if not low_cost:
        return settings.investigation_cost_cap_usd
    return min(settings.investigation_cost_cap_usd, settings.low_cost_cap_usd)


def _settings_keys(settings: Settings) -> dict[str, str]:
    """Provider name -> key value for the base keys set in settings (.env)."""
    pairs = {
        "openai": settings.openai_api_key,
        "anthropic": settings.anthropic_api_key,
        "gemini": settings.gemini_api_key,
        "tavily": settings.tavily_api_key,
    }
    return {
        name: secret.get_secret_value()
        for name, secret in pairs.items()
        if secret is not None and secret.get_secret_value()
    }


def build_key_check(settings: Settings) -> KeyCheck:
    """Refuses an ask before a run starts when a base key is missing from the request,
    settings and environment. Raises MissingKeyError, which names variables only."""
    from_settings = _settings_keys(settings)

    def check(supplied: Mapping[str, str]) -> None:
        missing = missing_base_keys(
            {**from_settings, **supplied}, configured_providers(os.environ)
        )
        if missing:
            raise MissingKeyError(missing)

    return check


def build_run_investigation(
    settings: Settings, engine: Engine, *, durable: bool = False
) -> RunInvestigation:
    """The runner the API uses. Each call builds a graph for that session's history.
    `durable` (workers, 7.4) checkpoints each node, so a restart resumes the run."""
    models = load_tier_models()
    store = PageStore(settings.page_store_dir)
    embedder = _embedder(settings.embedding_device)
    from_settings = _settings_keys(settings)
    checkpointer = PostgresCheckpointSaver(engine) if durable else None

    def run(
        investigation_id: UUID,
        session_id: UUID,
        query: str,
        on_stage: StageSink,
        source: str = "all",
        *,
        review: bool = False,
        review_before_answer: bool = False,
        low_cost: bool = False,
        time_gate: bool = False,
        keys: Mapping[str, str] | None = None,
        resume: InvestigationState | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> RunOutcome:
        if source not in ("all", "github"):
            raise ValueError(f"unknown source {source!r}")
        github_only = source == "github"
        # A resumed run keeps the mode it started in, whatever this call says.
        if resume is not None:
            low_cost = bool(resume.get("low_cost"))
        # Request keys win over the keys in settings, for this run only.
        supplied = {**from_settings, **dict(keys or {})}
        # Low-cost: cheap models only, no vision worker, one iteration, lower cap.
        # A tier with no model whose key is set stops the run before any call.
        tiers = usable_tiers(
            low_cost_tier_models(models) if low_cost else models,
            supplied,
            configured_providers(os.environ),
        )
        completer: Completer = RetryingCompleter(LiteLLMCompleter(api_keys=supplied))
        if durable:
            # A re-run reads finished replies from here instead of paying again (7.4).
            completer = DurableCompleter(
                inner=completer, store=CallCache(engine, investigation_id)
            )
        llm = StructuredClient(
            completer=completer,
            models=tiers,
            max_output_tokens=2048,
        )
        limits = Limits(
            max_tokens=2_000_000,
            max_cost_usd=run_cap_usd(settings, low_cost=low_cost),
            max_calls=200,
            max_seconds=900.0,
        )
        with Session(engine) as db:
            prior = SessionRepository(db).prior_verdicts(session_id)
        http = httpx.Client(timeout=HTTP_TIMEOUT_SECONDS, follow_redirects=False)
        visual_for = stored_visual_candidates(
            search=lambda query, filters, k: _dense_hits(
                engine, embedder, query, filters, k, session_id
            ),
            image_of=lambda evidence_id: _image_of(engine, store, evidence_id),
            k=STORED_VISUAL_K,
        )
        if low_cost:
            visual_for = None
        try:
            workers = _workers(
                settings=settings,
                http=http,
                llm=llm,
                engine=engine,
                store=store,
                tavily_key=supplied.get("tavily"),
                search_cache=CallCache(engine, investigation_id) if durable else None,
                scope=session_id,
            )
            if github_only:
                # A follow-up searches GitHub only, and keeps the session's earlier
                # evidence without settling its claims, so every claim is searched.
                workers = {
                    **workers,
                    "scout": Scout({"scholarly": workers["github-scholarly"]}),
                }
            if github_only:
                ablation = GITHUB_FOLLOW_UP
            else:
                ablation = LOW_COST if low_cost else FULL
            graph = build_graph(
                checkpointer=checkpointer,
                client=llm,
                workers=workers,
                load=evidence_loader(engine, session_id),
                today=date.today,
                prior=prior,
                visual_for=visual_for,
                ablation=ablation,
                settle_prior=not github_only,
            )
            iterations = 1 if low_cost else settings.investigation_iterations
            if resume is not None:
                return advance_investigation(
                    resume,
                    iteration_limit=iterations,
                    graph=graph,
                    on_stage=on_stage,
                    cancelled=cancelled,
                )
            return start_investigation(
                query,
                session_id=session_id,
                investigation_id=investigation_id,
                limits=limits,
                iteration_limit=iterations,
                graph=graph,
                on_stage=on_stage,
                review=review,
                review_before_answer=review_before_answer,
                low_cost=low_cost,
                time_gate_seconds=settings.time_gate_seconds if time_gate else None,
                cancelled=cancelled,
            )
        finally:
            http.close()

    return run


def _fail_interrupted_runs(engine: Engine, reserved_usd: Decimal) -> int:
    """Best effort: a database that is down must not stop the API from starting."""
    try:
        with Session(engine) as db:
            failed = SessionRepository(db).fail_interrupted(reserved_usd=reserved_usd)
            db.commit()
    except SQLAlchemyError:
        log.warning("interrupted_runs_sweep_skipped")
        return 0
    return failed


def production_app() -> FastAPI:
    """Factory for `uvicorn substantiate.api.composition:production_app --factory`."""
    settings = Settings()
    keys = settings.key_set()
    if not keys:
        # The API spends money. It must not start open.
        raise RuntimeError(
            "API_KEYS is not set. Add at least one key to .env. "
            "See the Quick start in README.md."
        )
    engine = make_engine(settings.database_url)
    if settings.run_mode != "queue":
        # In-process runs die with the process. Fail the ones it left behind, so they
        # do not hold the session's Send button. Assumes one API process per database.
        failed = _fail_interrupted_runs(engine, settings.investigation_cost_cap_usd)
        if failed:
            log.warning("interrupted_runs_failed", count=failed)
    # A malformed key stops the start here, not on the first upload.
    upload_key = (
        load_key(settings.substantiate_data_key.get_secret_value())
        if settings.substantiate_data_key is not None
        else None
    )
    return create_app(
        engine,
        runner=build_run_investigation(settings, engine),
        key_check=build_key_check(settings),
        configured_keys=configured_variables(settings),
        upload_dir=settings.upload_dir,
        upload_key=upload_key,
        upload_embedder=_embedder(settings.embedding_device),
        upload_parsers=upload_registry(health_records=settings.health_records_enabled),
        max_upload_bytes=settings.max_upload_bytes,
        page_store=PageStore(settings.page_store_dir),
        api_keys=keys,
        cors_origins=settings.origin_list(),
        max_body_bytes=settings.max_body_bytes,
        rate_limit_per_minute=settings.rate_limit_per_minute,
        investigation_cost_cap_usd=settings.investigation_cost_cap_usd,
        daily_cost_cap_usd=settings.daily_cost_cap_usd,
        kill_switch=settings.kill_switch,
        review_search_limit=settings.review_search_limit,
        queue_mode=settings.run_mode == "queue",
        api_docs=settings.api_docs,
    )


def replay_app() -> FastAPI:
    """Factory for `uvicorn substantiate.api.composition:replay_app --factory`: the
    read-only replay (step 266). Builds no database engine, no model client and no
    search provider. Public: it holds no keys and spends nothing."""
    settings = ReplaySettings()
    store = ReplayStore.from_folder(settings.replay_dir / "investigations")
    return create_app(
        None,
        page_store=PageStore(settings.replay_dir / "pages"),
        store=store,
        replay=store,
    )
