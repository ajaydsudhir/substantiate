"""Read-only check: which stored passages does the knowledge-base retriever return?

Run from the repo root, in the shell where .env is set up:

    uv run --group ml python spikes/retrieval_check.py "What is a transformer?" 20

Arguments: the question, then how many passages to show (default 20).
It embeds the question locally and reads the database. It writes nothing and calls
no model or search API. Each row shows the rank, the fused (RRF) score, the source
origin and the start of the passage. The last line counts the seeded origins.
"""

import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from substantiate.api.composition import _lazy_reranker, _StoredHybrid
from substantiate.ingestion.embedding import SentenceTransformerEmbedder
from substantiate.retrieval.filters import Filters
from substantiate.settings import Settings
from substantiate.storage.engine import make_engine
from substantiate.storage.orm import EvidenceRow, SourceRow

SEEDED = (
    "wikipedia.org/wiki/Transformer_(deep_learning_architecture)",
    "wikipedia.org/wiki/Large_language_model",
    "wikipedia.org/wiki/Retrieval-augmented_generation",
    "wikipedia.org/wiki/Hallucination_(artificial_intelligence)",
    "wikipedia.org/wiki/Backpropagation",
    "nist.gov/itl/ai-risk-management-framework",
)


def main() -> int:
    query = (
        sys.argv[1] if len(sys.argv) > 1 else "What is the transformer architecture?"
    )
    k = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    settings = Settings()
    engine = make_engine(settings.database_url)
    embedder = SentenceTransformerEmbedder(device=settings.embedding_device)

    with Session(engine) as db:
        hits = _StoredHybrid(engine, embedder, _lazy_reranker()).retrieve(
            query, Filters(), k
        )
        seeded_hits = 0
        for rank, hit in enumerate(hits, start=1):
            origin = db.scalar(
                select(SourceRow.origin)
                .join(EvidenceRow, EvidenceRow.source_id == SourceRow.id)
                .where(EvidenceRow.id == hit.evidence_id)
            )
            origin = origin or "(no origin)"
            if any(marker in origin for marker in SEEDED):
                seeded_hits += 1
            text = " ".join(hit.content.split())[:100]
            print(f"{rank:>2}  {hit.score:.3f}  {origin}  |  {text}")

    print(f"\nseeded origins in top {len(hits)}: {seeded_hits}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
