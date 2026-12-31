"""Application factory. Routes are added by the modules that own them."""

import threading
from collections.abc import AsyncGenerator, Callable, Mapping
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path
from typing import cast

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import Engine

from substantiate.api.deps import utc_now
from substantiate.api.export import router as export_router
from substantiate.api.investigations import router as investigations_router
from substantiate.api.read_port import ReadStore, SqlReadStore
from substantiate.api.reading import router as reading_router
from substantiate.api.replay import ReplayStore
from substantiate.api.security import (
    AUTH_FAILURES_PER_MINUTE,
    BodySizeLimit,
    FrontendHeaders,
    HitLimiter,
    RateLimiter,
    rate_limit,
    require_api_key,
)
from substantiate.api.service import InvestigationService, RunInvestigation
from substantiate.api.sessions import router as sessions_router
from substantiate.api.sources import router as sources_router
from substantiate.api.tracing import RequestIdMiddleware
from substantiate.api.uploads import router as uploads_router
from substantiate.ingestion.embedding import Embedder
from substantiate.ingestion.page_store import PageStore
from substantiate.ingestion.parsers.registry import ParserRegistry
from substantiate.logging_setup import configure_logging
from substantiate.storage.rate_limits import PostgresRateLimiter

API_PREFIX = "/v1"


def _limiter(engine: Engine | None, limit: int) -> HitLimiter:
    """Shared through Postgres when there is a database, so every API process counts
    together. Without one (replay), the count stays in this process."""
    if engine is None:
        return RateLimiter(limit=limit)
    return PostgresRateLimiter(engine, limit=limit)


UPLOAD_PATH = f"{API_PREFIX}/uploads"


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncGenerator[None]:
    configure_logging()
    yield


def _health_router() -> APIRouter:
    router = APIRouter(tags=["health"])

    @router.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return router


# The built React bundle (`just web-build`).
WEB_DIR = Path(__file__).resolve().parent.parent / "web"


async def _validation_error(_request: Request, error: Exception) -> JSONResponse:
    # The default 422 echoes each failing input, and a body may hold provider keys.
    # Registered for RequestValidationError only.
    errors = [
        {name: value for name, value in item.items() if name != "input"}
        for item in cast(RequestValidationError, error).errors()
    ]
    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(errors)})


# Checks the base keys of a request before an ask starts a run. Raises MissingKeyError.
KeyCheck = Callable[[Mapping[str, str]], None]


def create_app(
    engine: Engine | None = None,
    *,
    runner: RunInvestigation | None = None,
    page_store: PageStore | None = None,
    api_keys: frozenset[str] = frozenset(),
    cors_origins: tuple[str, ...] = (),
    max_body_bytes: int = 16_384,
    rate_limit_per_minute: int | None = None,
    investigation_cost_cap_usd: Decimal | None = None,
    daily_cost_cap_usd: Decimal | None = None,
    kill_switch: bool = False,
    review_search_limit: int = 2,
    queue_mode: bool = False,
    api_docs: bool = False,
    store: ReadStore | None = None,
    replay: ReplayStore | None = None,
    key_check: KeyCheck | None = None,
    configured_keys: frozenset[str] = frozenset(),
    upload_dir: Path | None = None,
    upload_key: bytes | None = None,
    upload_embedder: Embedder | None = None,
    upload_parsers: ParserRegistry | None = None,
    max_upload_bytes: int = 25 * 1024 * 1024,
) -> FastAPI:
    """Without an engine, routes that need the database answer 503. `store` defaults to
    the SQL store on `engine`. With `replay`, the app serves recorded investigations
    only: asks, sessions and decisions follow the replay rules (step 266).

    Without a runner, asking a question answers 503. Without a page store, page
    images answer 404. With `kill_switch`, asking answers 503 and no run starts.
    `daily_cost_cap_usd` limits one UTC day's spending. It needs the per-run cap too.
    """
    # With keys set (production), the interactive docs and the schema URL are off
    # unless `api_docs` turns them on. Without keys (local development and tests),
    # they stay on.
    docs_on = api_docs or not api_keys
    app = FastAPI(
        title="Substantiate",
        version="0.1.0",
        description="Evidence-centric research API: answers with checked citations.",
        lifespan=_lifespan,
        docs_url="/docs" if docs_on else None,
        redoc_url="/redoc" if docs_on else None,
        openapi_url="/openapi.json" if docs_on else None,
    )
    app.state.engine = engine
    app.state.replay = replay
    if store is None and engine is not None:
        store = SqlReadStore(engine)
    app.state.store = store
    app.state.clock = utc_now
    app.state.page_store = page_store
    app.state.api_keys = frozenset(api_keys)
    app.state.auth_failures = _limiter(engine, AUTH_FAILURES_PER_MINUTE)
    # Shared by asks and session closes, so the two cannot interleave.
    app.state.admission = threading.Lock()
    app.state.cost_cap_usd = investigation_cost_cap_usd
    app.state.kill_switch = kill_switch
    app.state.key_check = key_check
    # Variable names with a value on the server (never the values); see api/sources.py.
    app.state.configured_keys = frozenset(configured_keys)
    # None: uploads answer 503. The upload root holds files by content hash.
    app.state.upload_dir = upload_dir
    app.state.upload_key = upload_key
    # Parses an uploaded PDF into passages. None: uploads are stored, not parsed.
    app.state.upload_embedder = upload_embedder
    # Kinds with no parser here are stored, not parsed (the user guide says so).
    app.state.upload_parsers = upload_parsers
    app.state.rate_limiter = (
        _limiter(engine, rate_limit_per_minute)
        if rate_limit_per_minute is not None
        else None
    )
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(cors_origins),
            allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
            allow_headers=["Content-Type", "X-API-Key"],
            expose_headers=["X-Request-ID"],
        )
    app.add_middleware(
        BodySizeLimit,
        max_bytes=max_body_bytes,
        per_path={UPLOAD_PATH: max_upload_bytes},
    )
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_middleware(RequestIdMiddleware)
    app.state.investigations = (
        InvestigationService(
            engine,
            runner,
            run_cap_usd=investigation_cost_cap_usd,
            daily_cap_usd=daily_cost_cap_usd,
            admission=app.state.admission,
            review_search_limit=review_search_limit,
            queue_mode=queue_mode,
        )
        if engine is not None and runner is not None
        else None
    )
    app.include_router(_health_router(), prefix=API_PREFIX)
    guarded = [Depends(require_api_key), Depends(rate_limit)]
    app.include_router(sessions_router, prefix=API_PREFIX, dependencies=guarded)
    app.include_router(investigations_router, prefix=API_PREFIX, dependencies=guarded)
    app.include_router(reading_router, prefix=API_PREFIX, dependencies=guarded)
    app.include_router(export_router, prefix=API_PREFIX, dependencies=guarded)
    app.include_router(sources_router, prefix=API_PREFIX, dependencies=guarded)
    app.include_router(uploads_router, prefix=API_PREFIX, dependencies=guarded)
    app.add_middleware(FrontendHeaders)
    # Static files only: no page holds a secret, and every data call carries X-API-Key.
    app.mount("/app", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app
