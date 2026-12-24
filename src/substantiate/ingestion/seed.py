"""Pre-load a curated set of AI/ML pages into the knowledge base before the demo.

Each page takes the path of a live search result: fetch, HTML parse, local
embedding, storage. No model or search API is called. A page that cannot be read
is reported and skipped, and the rest still load.

    uv run python -m substantiate.ingestion.seed
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

import httpx

from substantiate.agents.search_ingest import Ingest, IngestError
from substantiate.agents.web_ingest import make_web_ingest
from substantiate.domain.budget import Budget, Limits
from substantiate.domain.enums import SourceType
from substantiate.ingestion.addresses import public_only
from substantiate.ingestion.embedding import SentenceTransformerEmbedder
from substantiate.ingestion.fetcher import Fetcher
from substantiate.retrieval.interfaces import SearchResult
from substantiate.settings import Settings
from substantiate.storage.engine import make_engine

HTTP_TIMEOUT_SECONDS = 30.0
# Seeding calls no model. The cost cap only guards against a change that would.
SEED_COST_CAP_USD = Decimal("0.01")


@dataclass(frozen=True)
class SeedPage:
    url: str
    source_type: SourceType


SEED_PAGES: tuple[SeedPage, ...] = (
    SeedPage(
        "https://en.wikipedia.org/wiki/Transformer_(deep_learning_architecture)",
        SourceType.WIKI_ARTICLE,
    ),
    SeedPage(
        "https://en.wikipedia.org/wiki/Large_language_model",
        SourceType.WIKI_ARTICLE,
    ),
    SeedPage(
        "https://en.wikipedia.org/wiki/Retrieval-augmented_generation",
        SourceType.WIKI_ARTICLE,
    ),
    SeedPage(
        "https://en.wikipedia.org/wiki/Hallucination_(artificial_intelligence)",
        SourceType.WIKI_ARTICLE,
    ),
    SeedPage(
        "https://en.wikipedia.org/wiki/Backpropagation",
        SourceType.WIKI_ARTICLE,
    ),
    SeedPage(
        "https://www.nist.gov/itl/ai-risk-management-framework",
        SourceType.OFFICIAL_REPORT,
    ),
)


@dataclass(frozen=True)
class SeedOutcome:
    url: str
    # None when the page was skipped; `reason` then says why.
    evidence_count: int | None
    reason: str | None = None


def seed(pages: Sequence[SeedPage], *, ingest: Ingest) -> list[SeedOutcome]:
    if not pages:
        return []
    budget = Budget(
        limits=Limits(
            max_tokens=1,
            max_cost_usd=SEED_COST_CAP_USD,
            max_calls=len(pages),
            max_seconds=3600.0,
        )
    )
    outcomes: list[SeedOutcome] = []
    for page in pages:
        result = SearchResult(
            provider="seed",
            title=page.url,
            url=page.url,
            origin=page.url,
            source_type=page.source_type,
            published_on=None,
            snippet="",
        )
        try:
            outcome = ingest(result, page.url, budget)
        except IngestError as error:
            outcomes.append(SeedOutcome(page.url, None, str(error)))
            continue
        budget = outcome.budget
        outcomes.append(SeedOutcome(page.url, len(outcome.evidence_ids)))
    return outcomes


def main() -> int:  # pragma: no cover - needs the database and network
    settings = Settings()
    engine = make_engine(settings.database_url)
    fetcher = Fetcher(
        httpx.Client(timeout=HTTP_TIMEOUT_SECONDS, follow_redirects=False),
        check_url=public_only,
    )
    ingest = make_web_ingest(
        engine=engine,
        fetcher=fetcher,
        embedder=SentenceTransformerEmbedder(device=settings.embedding_device),
    )
    outcomes = seed(SEED_PAGES, ingest=ingest)
    for outcome in outcomes:
        if outcome.reason is None:
            print(f"stored {outcome.evidence_count} passages from {outcome.url}")
        else:
            print(f"skipped {outcome.url}: {outcome.reason}")
    return 0 if all(o.reason is None for o in outcomes) else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
