"""Resumable background ingest: one document at a time, checkpointed.

Each document is committed by its own run (see `vidore_corpus` and
`unidoc_corpus`). After a commit, one JSON line goes to the checkpoint file and
is flushed to disk. A restart reads the checkpoint and skips documents already
marked done. A kill between commit and checkpoint only repeats that document,
and the content-hash rules make the repeat add nothing.

A line cut short by a kill is ignored when reading, so it cannot stop a restart.

Run it:
    uv run --group ml python -m substantiate.ingestion.job --dataset vidore-finance
"""

import argparse
import json
import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import structlog
from sqlalchemy import Engine

from substantiate.ingestion.embedding import Embedder
from substantiate.ingestion.page_store import PageStore
from substantiate.jsonl import start_fresh_line

log = structlog.get_logger()
DATASETS = ("vidore-finance", "vidore-cs", "unidoc-finance")


@dataclass
class JobSummary:
    total: int
    skipped: list[str] = field(default_factory=list)  # done in an earlier run
    done: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)


def read_checkpoint(path: Path) -> dict[str, str]:
    """Key -> last recorded status. Unparsable lines (a cut-off write) are skipped."""
    if not path.exists():
        return {}
    statuses: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict) and "key" in record and "status" in record:
            statuses[str(record["key"])] = str(record["status"])
    return statuses


def _append(path: Path, record: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    start_fresh_line(path)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def run_checkpointed(
    keys: Sequence[str],
    run_one: Callable[[str], dict[str, object]],
    *,
    checkpoint: Path,
    failure_types: tuple[type[BaseException], ...] = (),
) -> JobSummary:
    """Run `run_one` for each key not already done, recording each outcome.

    `run_one` commits its own work and returns the counts to record. An
    exception in `failure_types` is recorded as failed and the run goes on.
    Any other exception stops the run; the keys before it stay done.
    """
    statuses = read_checkpoint(checkpoint)
    summary = JobSummary(total=len(keys))
    for key in keys:
        if statuses.get(key) == "done":
            summary.skipped.append(key)
            continue
        try:
            counts = run_one(key)
        except failure_types as error:
            _append(
                checkpoint,
                {"key": key, "status": "failed", "error": str(error)},
            )
            summary.failed.append(key)
            log.warning("ingest_document_failed", key=key, error=str(error))
            continue
        _append(checkpoint, {"key": key, "status": "done", **counts})
        summary.done.append(key)
        log.info("ingest_document_done", key=key, **counts)
    log.info(
        "ingest_job_finished",
        total=summary.total,
        skipped=len(summary.skipped),
        done=len(summary.done),
        failed=len(summary.failed),
    )
    return summary


def vidore_keys(corpus_dir: Path) -> list[str]:
    from substantiate.ingestion.vidore_corpus import corpus_doc_ids

    return corpus_doc_ids(corpus_dir)


def vidore_run_one(
    engine: Engine,
    root: Path,
    store: PageStore,
    embedder: Embedder,
) -> Callable[[str], dict[str, object]]:
    """One ViDoRe document per call: read its pages, ingest, commit."""
    from sqlalchemy.orm import Session

    from substantiate.ingestion.vidore_corpus import (
        ingest_document,
        read_document_pages,
        read_documents,
    )

    documents = read_documents(root / "documents_metadata")
    corpus = root / "corpus"

    def run(doc_id: str) -> dict[str, object]:
        if doc_id not in documents:
            raise ValueError(f"{doc_id} has no metadata row")
        pages = list(read_document_pages(corpus, doc_id))
        with Session(engine) as session:
            report = ingest_document(
                session,
                info=documents[doc_id],
                pages=pages,
                store=store,
                embedder=embedder,
            )
            session.commit()
        return {
            "pages": len(pages),
            "units": report.units,
            "created": report.evidence_created,
            "reused": report.evidence_reused,
        }

    return run


def unidoc_keys(root: Path) -> list[str]:
    """Finance documents named by a question, with their PDFs extracted to disk."""
    from substantiate.ingestion.unidoc_corpus import extract_pdfs, referenced_pages

    files = sorted((root / "data").glob("finance-*.parquet"))
    if not files:
        raise FileNotFoundError(f"no finance parquet under {root / 'data'}")
    wanted = sorted(referenced_pages(files))
    missing = extract_pdfs(root / "finance_pdfs.tar.gz", wanted, root / "pdfs")
    if missing:
        log.warning("unidoc_documents_not_in_archive", count=len(missing))
    return [doc_id for doc_id in wanted if doc_id not in missing]


def unidoc_run_one(
    engine: Engine,
    root: Path,
    store: PageStore,
    embedder: Embedder,
) -> Callable[[str], dict[str, object]]:
    """One UniDoc document per call: read its PDF, ingest, commit."""
    from sqlalchemy.orm import Session

    from substantiate.ingestion.parsers.pdf_document import ingest_pdf
    from substantiate.ingestion.unidoc_corpus import source_for

    def run(doc_id: str) -> dict[str, object]:
        body = (root / "pdfs" / f"{doc_id}.pdf").read_bytes()
        with Session(engine) as session:
            report = ingest_pdf(
                session,
                source=source_for(doc_id),
                body=body,
                store=store,
                embedder=embedder,
            )
            session.commit()
        return {
            "units": report.units,
            "created": report.evidence_created,
            "reused": report.evidence_reused,
        }

    return run


def _main(argv: list[str] | None = None) -> int:  # pragma: no cover - needs services
    from substantiate.ingestion.embedding import SentenceTransformerEmbedder
    from substantiate.settings import Settings
    from substantiate.storage.engine import make_engine

    parser = argparse.ArgumentParser(description="Resumable ingest of one dataset.")
    parser.add_argument("--dataset", required=True, choices=DATASETS)
    parser.add_argument("--data-root", type=Path, default=Path("data/raw"))
    parser.add_argument("--pages-root", type=Path, default=Path("data/pages"))
    parser.add_argument("--checkpoint", type=Path, default=None)
    args = parser.parse_args(argv)

    checkpoint = args.checkpoint or Path("data/runs") / f"ingest-{args.dataset}.jsonl"
    engine = make_engine(Settings().database_url)
    store = PageStore(args.pages_root)
    embedder = SentenceTransformerEmbedder(device="cuda")

    failure_types: tuple[type[BaseException], ...] = ()
    if args.dataset.startswith("vidore-"):
        root = args.data_root / args.dataset
        keys = vidore_keys(root / "corpus")
        run_one = vidore_run_one(engine, root, store, embedder)
    else:
        from substantiate.ingestion.parsers.pdf import PdfParseError

        root = args.data_root / "unidoc-finance-pdfs"
        keys = unidoc_keys(root)
        run_one = unidoc_run_one(engine, root, store, embedder)
        failure_types = (PdfParseError,)

    summary = run_checkpointed(
        keys,
        run_one,
        checkpoint=checkpoint,
        failure_types=failure_types,
    )
    print(
        f"total={summary.total} skipped={len(summary.skipped)} "
        f"done={len(summary.done)} failed={len(summary.failed)}"
    )
    return 0 if not summary.failed else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_main())
