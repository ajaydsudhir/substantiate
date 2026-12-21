"""UniDoc-Bench finance documents: PDFs from the archive, ingested as evidence.

The archive `finance_pdfs.tar.gz` holds `finance/<id>.pdf` (macOS `._` files are
skipped). The question parquet names gold pages as
`images/finance/<id>/<id>_page_NNNN.png`, with NNNN 1-based. Only documents that
some finance question points at are ingested: that is the chosen subset.

The archive has no page images, so each page is rendered (see
`pdf_document.ingest_pdf`). Licence: CC BY-NC 4.0, with the GPT-4.1 terms
(ADR 0007). Stored text is evaluation material only; it must not reach the
public demo.
"""

import ast
import re
import tarfile
import uuid
from collections.abc import Sequence
from pathlib import Path

import pyarrow.parquet as pq

from substantiate.domain.enums import SourceType
from substantiate.domain.evidence import Source

DATASET_URL = "https://huggingface.co/datasets/Salesforce/UniDoc-Bench"
_PAGE_PATH = re.compile(r"/(\d+)/\d+_page_(\d+)\.png$")


def referenced_pages(parquet_files: list[Path]) -> dict[str, set[int]]:
    """Document id -> 1-based page numbers named by gold or long-document paths."""
    pages: dict[str, set[int]] = {}
    for file in parquet_files:
        table = pq.read_table(file, columns=["gt_image_paths", "longdoc_image_paths"])
        for row in table.to_pylist():
            for column in ("gt_image_paths", "longdoc_image_paths"):
                for path in _as_list(row[column]):
                    match = _PAGE_PATH.search(path)
                    if match is None:
                        continue
                    doc_id, page = match.group(1), int(match.group(2))
                    pages.setdefault(doc_id, set()).add(page)
    return pages


def _as_list(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v) for v in value]
    try:
        parsed = ast.literal_eval(str(value))
    except ValueError, SyntaxError:
        return []  # a malformed cell names no pages; it is not a reason to stop
    return [str(v) for v in parsed] if isinstance(parsed, list) else []


def archive_members(archive: Path) -> dict[str, str]:
    """Document id -> member name of its PDF in the archive."""
    members: dict[str, str] = {}
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar.getmembers():
            name = member.name
            if not member.isfile() or not name.endswith(".pdf"):
                continue
            base = name.rsplit("/", 1)[-1]
            if base.startswith("._"):
                continue
            members[base.removesuffix(".pdf")] = name
    return members


def source_for(doc_id: str) -> Source:
    # A path, not a fragment: lineage keys drop fragments, so "#finance/<id>" would
    # collapse every document into one source.
    origin = f"{DATASET_URL}/finance/{doc_id}.pdf"
    return Source(
        id=uuid.uuid5(uuid.NAMESPACE_URL, origin),
        source_type=SourceType.OTHER,
        origin=origin,
    )


def extract_pdfs(archive: Path, doc_ids: Sequence[str], out_dir: Path) -> list[str]:
    """Write the PDFs of the given documents to out_dir. Returns ids not in the archive.

    Files already on disk are kept, so a rerun extracts nothing again.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    members = archive_members(archive)
    missing: list[str] = []
    with tarfile.open(archive, "r:gz") as tar:
        for doc_id in doc_ids:
            target = out_dir / f"{doc_id}.pdf"
            if target.exists():
                continue
            if doc_id not in members:
                missing.append(doc_id)
                continue
            handle = tar.extractfile(members[doc_id])
            if handle is None:
                missing.append(doc_id)
                continue
            temporary = out_dir / f"{doc_id}.pdf.tmp"
            temporary.write_bytes(handle.read())
            temporary.replace(target)
    return missing
