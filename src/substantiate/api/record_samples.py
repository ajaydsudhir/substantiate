"""Record the sample investigations for the replay demo (step 267, ADR 0019).

Each question goes through the real API: a new session, one ask, the run to its end,
then `write_recording` snapshots it through the read port. So every recording is what
the API returned, and it is written to `replay/investigations/<question id>.json`.

The pipeline is the real one (graph, verifier, sufficiency, draft, citation check) with
live model calls, which cost money. The text corpus is the 18 gap-set abstracts, stored
in the database and searched with BM25 (no search provider, no web images). The visual
case is one ViDoRe V3 finance page (SEC public domain, ADR 0007), ingested through the
production PDF path (Docling tables and their page images), and read by the production
multimodal worker through the stored-visual candidate rule. Dates are the real current
date: the freshness rule applies as it does in the product.

Spend is capped in total (`--cap-usd`, USD 0.50 approved for step 267) and per question.
A run that does not end answered is reported and not recorded.

    uv run python -m substantiate.api.record_samples \\
        --database-url postgresql+psycopg://... --cap-usd 0.50
"""

import argparse
import io
import json
from collections.abc import Callable, Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

import pyarrow.parquet as pq
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.agents.interfaces import Bounds
from substantiate.agents.reader import VisualReader
from substantiate.agents.retriever_worker import RetrieverWorker
from substantiate.agents.scout import Scout
from substantiate.agents.visual_sources import stored_visual_candidates
from substantiate.api import recording
from substantiate.api.app import create_app
from substantiate.api.composition import (
    STORED_VISUAL_K,
    VISUAL_MAX_CALLS,
    VISUAL_MAX_STEPS,
    _dense_hits,
    _image_of,
    _StoredHybrid,
    evidence_loader,
)
from substantiate.api.investigations import SESSION_HEADER
from substantiate.api.read_port import SqlReadStore
from substantiate.api.schemas import status_of
from substantiate.api.service import RunInvestigation
from substantiate.domain.budget import Limits
from substantiate.domain.enums import SourceType
from substantiate.domain.evidence import Source
from substantiate.evaluation.agent_b4 import ITERATION_LIMIT
from substantiate.evaluation.dataset import Question
from substantiate.evaluation.evidence_first import K, build_corpus
from substantiate.evaluation.full_run import GAPSET_ITEMS
from substantiate.evaluation.gapset_adapter import GapSetAdapter
from substantiate.ingestion.embedding import SentenceTransformerEmbedder
from substantiate.ingestion.page_store import PageStore
from substantiate.ingestion.pipeline import IngestReport
from substantiate.llm.client import StructuredClient
from substantiate.llm.litellm_completer import LiteLLMCompleter
from substantiate.llm.retry import RetryingCompleter
from substantiate.llm.tiers import load_tier_models
from substantiate.orchestration.graph import build_graph
from substantiate.orchestration.run import (
    RunOutcome,
    StageSink,
    start_investigation,
)
from substantiate.orchestration.state import InvestigationState
from substantiate.settings import Settings
from substantiate.storage.engine import make_engine
from substantiate.storage.repositories import EvidenceRepository, SourceRepository
from substantiate.storage.session_repository import SessionRepository

# Nine text questions, one per topic, from the verified gap set. The tenth, the visual
# case, is VISUAL_QUESTION.
SAMPLE_IDS = (
    "emergent-abilities-01",
    "kaplan-scaling-02",
    "dense-vs-bm25-zero-shot-01",
    "long-context-position-01",
    "model-collapse-01",
    "llm-judge-agreement-01",
    "sycophancy-01",
    "self-rag-factuality-01",
    "qlora-4bit-loss-01",
)
# The visual case: one ViDoRe V3 finance page (corpus_id 10 is query 0's relevant page).
VIDORE_CORPUS = Path("data/raw/vidore-finance/corpus")
VISUAL_CORPUS_ID = 10
VISUAL_ORIGIN = "vidore-finance:jpmorgan_chase_2024#page-108"
VISUAL_QUESTION = Question(
    id="vidore-finance-jpmorgan-repurchase-01",
    dataset="vidore-finance",
    text=(
        "Did JPMorganChase execute more than half of its planned $30 billion "
        "stock repurchase program by year-end?"
    ),
)
DEFAULT_CAP_USD = Decimal("0.50")
PER_QUESTION_USD = Decimal("0.05")
DEFAULT_OUT = Path("replay/investigations")
LIMITS = Limits(
    max_tokens=2_000_000,
    max_cost_usd=PER_QUESTION_USD,
    max_calls=200,
    max_seconds=900.0,
)


def store_corpus(engine: Engine) -> None:
    """The 18 gap-set abstracts as sources and evidence, with the ids BM25 returns."""
    with Session(engine) as db:
        for item in build_corpus():
            SourceRepository(db).get_or_add(
                Source(
                    id=item.evidence.source_id,
                    source_type=SourceType.PREPRINT,
                    origin=item.facts.origin,
                    published_on=item.facts.published_on,
                )
            )
            EvidenceRepository(db).get_or_add(item.evidence)
        db.commit()


def ingest_visual_page(
    engine: Engine,
    store: PageStore,
    embedder: SentenceTransformerEmbedder,
    corpus_dir: Path = VIDORE_CORPUS,
) -> IngestReport:
    """One ViDoRe page as a one-page PDF through the production PDF path. Docling
    finds its tables, and each table keeps the page image as its evidence image."""
    # Imported here: the ml group (Docling, pypdfium2) is optional at import time.
    from substantiate.ingestion.parsers.pdf_document import ingest_pdf

    rows = pq.read_table(
        corpus_dir,
        columns=["corpus_id", "image"],
        filters=[("corpus_id", "==", VISUAL_CORPUS_ID)],
    ).to_pylist()
    if len(rows) != 1:
        raise LookupError(
            f"corpus_id {VISUAL_CORPUS_ID} not found once in {corpus_dir}"
        )
    png = bytes(rows[0]["image"]["bytes"])
    buffer = io.BytesIO()
    Image.open(io.BytesIO(png)).convert("RGB").save(buffer, "PDF", resolution=100.0)
    source = Source(
        id=uuid5(NAMESPACE_URL, VISUAL_ORIGIN),
        source_type=SourceType.OFFICIAL_REPORT,
        origin=VISUAL_ORIGIN,
    )
    with Session(engine) as db:
        report = ingest_pdf(
            db,
            source=source,
            body=buffer.getvalue(),
            store=store,
            embedder=embedder,
            extraction_method="docling",
            page_images=[png],
        )
        db.commit()
    return report


def sample_runner(
    engine: Engine,
    client: StructuredClient,
    store: PageStore,
    embedder: SentenceTransformerEmbedder,
) -> RunInvestigation:
    """The API's runner. Text workers search the stored evidence (production hybrid
    retrieval). The multimodal worker reads the stored visual candidates."""
    # The production stored retrieval: hybrid search over every stored text item, so the
    # ViDoRe page ingested for the visual case is searchable next to the gap-set text.
    retriever = _StoredHybrid(engine, embedder)
    load = evidence_loader(engine)
    visual_for = stored_visual_candidates(
        search=lambda query, filters, k: _dense_hits(
            engine, embedder, query, filters, k
        ),
        image_of=lambda evidence_id: _image_of(engine, store, evidence_id),
        k=STORED_VISUAL_K,
    )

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
    ) -> RunOutcome:
        if review or review_before_answer or resume is not None:
            raise ValueError("sample recordings run without review")
        with Session(engine) as db:
            prior = SessionRepository(db).prior_verdicts(session_id)
        graph = build_graph(
            client=client,
            workers={
                "scout": Scout(
                    {
                        "web": RetrieverWorker("web", retriever, k=K),
                        "scholarly": RetrieverWorker("scholarly", retriever, k=K),
                    }
                ),
                "reader": VisualReader(
                    client,
                    bounds=Bounds(
                        max_steps=VISUAL_MAX_STEPS, max_calls=VISUAL_MAX_CALLS
                    ),
                ),
            },
            load=load,
            today=date.today,
            prior=prior,
            visual_for=visual_for,
        )
        return start_investigation(
            query,
            session_id=session_id,
            investigation_id=investigation_id,
            limits=LIMITS,
            iteration_limit=ITERATION_LIMIT,
            graph=graph,
            cancelled=cancelled,
            on_stage=on_stage,
        )

    return run


def _questions(ids: Sequence[str]) -> list[Question]:
    by_id = {q.id: q for q in GapSetAdapter(GAPSET_ITEMS).load("verified")}
    missing = [i for i in ids if i not in by_id]
    if missing:
        raise KeyError(f"not in the verified gap set: {missing}")
    return [by_id[i] for i in ids]


def record(
    engine: Engine,
    questions: Sequence[Question],
    out: Path,
    cap_usd: Decimal,
    store: PageStore,
    embedder: SentenceTransformerEmbedder,
) -> list[dict[str, object]]:
    """Ask each question in its own session and record the answered runs. Stops
    starting new questions once the total spend would pass `cap_usd`. Page images
    the recording cites are copied to `replay/pages` beside the recordings."""
    client = StructuredClient(
        completer=RetryingCompleter(LiteLLMCompleter()),
        models=load_tier_models(),
        max_output_tokens=2048,
    )
    replay_pages = PageStore(out.parent / "pages")
    app = create_app(engine, runner=sample_runner(engine, client, store, embedder))
    results: list[dict[str, object]] = []
    spent = Decimal(0)
    with TestClient(app) as api:
        for question in questions:
            if spent + PER_QUESTION_USD > cap_usd:
                results.append({"id": question.id, "outcome": "not run: cap"})
                continue
            session_id = api.post("/v1/sessions").json()["id"]
            asked = api.post(
                f"/v1/sessions/{session_id}/ask", json={"query": question.text}
            )
            if asked.status_code != 202:
                results.append(
                    {"id": question.id, "outcome": f"ask {asked.status_code}"}
                )
                continue
            investigation_id = asked.json()["investigation_id"]
            with api.stream(
                "GET",
                f"/v1/investigations/{investigation_id}/events",
                headers={SESSION_HEADER: session_id},
            ) as stream:
                stream.read()
            with SqlReadStore(engine).open() as port:
                record_row = port.record(UUID(investigation_id))
                if record_row is None:
                    results.append({"id": question.id, "outcome": "no record"})
                    continue
                spent += record_row.spent_usd or Decimal(0)
                status = status_of(record_row)
                entry: dict[str, object] = {
                    "id": question.id,
                    "status": status,
                    "answer_status": record_row.answer_status,
                    "spent_usd": str(record_row.spent_usd),
                }
                if status == "answered":
                    snapshot = recording.write_recording(port, UUID(investigation_id))
                    recording.save(snapshot, out / f"{question.id}.json")
                    images = recording.copy_page_images(snapshot, store, replay_pages)
                    entry["outcome"] = "recorded"
                    entry["images_copied"] = images
                else:
                    entry["outcome"] = "not answered: not recorded"
            results.append(entry)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Step 267: record replay samples.")
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--cap-usd", type=Decimal, default=DEFAULT_CAP_USD)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--pilot", type=int, default=None, help="first N questions")
    args = parser.parse_args(argv)

    settings = Settings()
    engine = make_engine(args.database_url)
    store = PageStore(settings.page_store_dir)
    embedder = SentenceTransformerEmbedder(device=settings.embedding_device)
    store_corpus(engine)
    report = ingest_visual_page(engine, store, embedder)
    print(json.dumps({"visual_page_ingest": str(report)}))
    questions = [*_questions(SAMPLE_IDS), VISUAL_QUESTION]
    if args.pilot is not None:
        questions = questions[: args.pilot]
    args.out.mkdir(parents=True, exist_ok=True)
    results = record(engine, questions, args.out, args.cap_usd, store, embedder)
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
