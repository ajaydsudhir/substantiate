"""PDF parser comparison for commit 30 (ADR 0006 input).

Two tracks, see spikes/README.md section 30:

* Track A, OmniDocBench page images (gold text and table cells). Image-input
  parsers only: Docling and Marker. pdfplumber and pypdfium2 need a PDF text
  layer, and these pages have none.
* Track B, real PDFs with no gold text: ViDoRe V3 finance and two arXiv papers.
  All four parsers. Measures text yield, table count, time and peak memory.

Usage (data goes to data/raw/parser, which git ignores):

    uv run --group ml python spikes/pdf_parser_bench.py prepare
    uv run --group ml python spikes/pdf_parser_bench.py run-all
    uv run --group ml python spikes/pdf_parser_bench.py report
"""

import json
import os
import random
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path("data/raw/parser")
SUBSET = ROOT / "subset"
OMNI = ROOT / "omnidocbench"
OUT = ROOT / "out"
PAGES_PER_DOC = 5
OMNI_SAMPLE = 20
SEED = 0
PDF_PARSERS = ["pdfplumber", "pypdfium2"]
IMAGE_PARSERS = ["docling", "marker"]
TRACK_B_PARSERS = PDF_PARSERS + IMAGE_PARSERS
PDF_SOURCES = {
    "vidore_jpm": ROOT / "vidore_finance/pdfs/jpmorgan_chase_2024.pdf",
    "vidore_citi": ROOT / "vidore_finance/pdfs/citigroup_2024.pdf",
    "vidore_cs_intro": ROOT / "vidore_cs/pdfs/Introduction_to_Computer_Science.pdf",
    "vidore_cs_python": ROOT / "vidore_cs/pdfs/Introduction_to_Python_Programming.pdf",
    "arxiv_attention": ROOT / "attention.pdf",
    "arxiv_colpali": ROOT / "colpali.pdf",
}
WORKER_TIMEOUT_S = 1800
TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{3,}")


def tokens(text: str) -> list[str]:
    """Lowercase word tokens; markup, LaTeX and punctuation drop out."""
    return re.findall(r"\w+", text.lower())


def prepare() -> None:
    import pypdfium2 as pdfium
    from huggingface_hub import hf_hub_download

    SUBSET.mkdir(parents=True, exist_ok=True)
    for name in [
        "Introduction_to_Computer_Science",
        "Introduction_to_Python_Programming",
    ]:
        hf_hub_download(
            "vidore/vidore_v3_computer_science",
            f"pdfs/{name}.pdf",
            repo_type="dataset",
            local_dir=ROOT / "vidore_cs",
        )
    for name, src in PDF_SOURCES.items():
        doc = pdfium.PdfDocument(str(src))
        n = min(PAGES_PER_DOC, len(doc))
        new = pdfium.PdfDocument.new()
        new.import_pages(doc, pages=list(range(n)))
        new.save(SUBSET / f"{name}.pdf")
        print(f"{name}: {n} pages")

    data = json.loads((OMNI / "OmniDocBench.json").read_text())
    with_tables = [
        p for p in data if any(x["category_type"] == "table" for x in p["layout_dets"])
    ]
    sample = random.Random(SEED).sample(with_tables, OMNI_SAMPLE)
    gold = []
    img_dir = OMNI / "images"
    img_dir.mkdir(exist_ok=True)
    for page in sample:
        name = page["page_info"]["image_path"]
        hf_hub_download(
            "opendatalab/OmniDocBench",
            f"images/{name}",
            repo_type="dataset",
            local_dir=OMNI,
        )
        text_parts, table_texts = [], []
        for item in sorted(page["layout_dets"], key=lambda x: int(x.get("order") or 0)):
            if item.get("ignore") in (True, "True"):
                continue
            if item["category_type"] == "table" and "html" in item:
                table_texts.append(
                    " ".join(tokens(re.sub(r"<[^>]+>", " ", item["html"])))
                )
            elif "text" in item:
                text_parts.append(item["text"])
        gold.append(
            {
                "id": name,
                "image": str(img_dir / name),
                "text": " ".join(text_parts),
                "tables": table_texts,
            }
        )
    (ROOT / "omni_gold.json").write_text(json.dumps(gold, indent=1))
    print(f"omnidocbench: {len(gold)} pages with tables, seed {SEED}")


def docs_for(track: str) -> list[dict[str, str]]:
    if track == "A":
        gold = json.loads((ROOT / "omni_gold.json").read_text())
        return [{"id": g["id"], "path": g["image"]} for g in gold]
    return [{"id": p.stem, "path": str(p)} for p in sorted(SUBSET.glob("*.pdf"))]


def parse_pdfplumber(path: str) -> tuple[str, int]:
    import pdfplumber

    text, tables = [], 0
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            text.append(page.extract_text() or "")
            tables += len(page.extract_tables())
    return "\n".join(text), tables


def parse_pypdfium2(path: str) -> tuple[str, int]:
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(path)
    text = [doc[i].get_textpage().get_text_range() for i in range(len(doc))]
    return "\n".join(text), 0


def run_worker(parser: str, track: str) -> dict[str, Any]:
    docs = docs_for(track)
    out: dict[str, Any] = {"parser": parser, "track": track, "load_s": 0.0, "docs": []}
    if parser in PDF_PARSERS and track == "A":
        out["skipped"] = "needs a PDF text layer; OmniDocBench pages are images"
        return out

    if parser == "docling":
        t0 = time.perf_counter()
        from docling.document_converter import DocumentConverter

        converter = DocumentConverter()
        out["load_s"] = time.perf_counter() - t0
    elif parser == "marker":
        t0 = time.perf_counter()
        from marker.converters.pdf import PdfConverter
        from marker.models import create_model_dict
        from marker.output import text_from_rendered

        marker = PdfConverter(artifact_dict=create_model_dict())
        out["load_s"] = time.perf_counter() - t0

    for doc in docs:
        t0 = time.perf_counter()
        if parser == "pdfplumber":
            text, tables = parse_pdfplumber(doc["path"])
        elif parser == "pypdfium2":
            text, tables = parse_pypdfium2(doc["path"])
        elif parser == "docling":
            result = converter.convert(doc["path"]).document
            text, tables = result.export_to_markdown(), len(result.tables)
        else:
            text, _, _ = text_from_rendered(marker(doc["path"]))
            tables = sum(1 for line in text.splitlines() if TABLE_SEP.match(line))
        out["docs"].append(
            {
                "id": doc["id"],
                "text": text,
                "tables": tables,
                "seconds": time.perf_counter() - t0,
            }
        )
    return out


def run_all() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for track, parsers in (("A", IMAGE_PARSERS + PDF_PARSERS), ("B", TRACK_B_PARSERS)):
        for parser in parsers:
            # timeout kills a hung worker (exit 124) so one parser cannot block the run
            cmd = [
                "timeout",
                str(WORKER_TIMEOUT_S),
                sys.executable,
                __file__,
                "worker",
                parser,
                track,
            ]
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)
            stdout = proc.stdout.read() if proc.stdout else ""
            _, status, usage = os.wait4(proc.pid, 0)
            if status != 0:
                print(
                    f"{track} {parser}: exit status {status}, see output below",
                    file=sys.stderr,
                )
                print(stdout[-2000:], file=sys.stderr)
                continue
            result = json.loads(stdout.strip().splitlines()[-1])
            result["peak_rss_mb"] = usage.ru_maxrss / 1024
            (OUT / f"{track}_{parser}.json").write_text(json.dumps(result, indent=1))
            print(
                f"{track} {parser}: {len(result['docs'])} docs, "
                f"peak {result['peak_rss_mb']:.0f} MiB"
            )


def report() -> None:
    from rapidfuzz.distance import Levenshtein

    gold = {g["id"]: g for g in json.loads((ROOT / "omni_gold.json").read_text())}
    print("Track A (OmniDocBench, 20 pages with tables)")
    print(
        "| Parser | Text normalised edit distance (lower is better) "
        "| Table token recall | s per page | Load s | Peak RSS MiB |"
    )
    print("|---|---|---|---|---|---|")
    for parser in IMAGE_PARSERS + PDF_PARSERS:
        path = OUT / f"A_{parser}.json"
        if not path.exists():
            print(f"| {parser} | not run | | | | |")
            continue
        res = json.loads(path.read_text())
        if "skipped" in res:
            print(f"| {parser} | skipped: {res['skipped']} | | | | |")
            continue
        eds, recalls, secs = [], [], []
        for doc in res["docs"]:
            g = gold[doc["id"]]
            pred = " ".join(tokens(doc["text"]))
            eds.append(
                Levenshtein.normalized_distance(" ".join(tokens(g["text"])), pred)
            )
            pred_counts = Counter(tokens(doc["text"]))
            for table in g["tables"]:
                want = Counter(table.split())
                hit = sum((want & pred_counts).values())
                recalls.append(hit / max(sum(want.values()), 1))
            secs.append(doc["seconds"])
        edit = sum(eds) / len(eds)
        recall = sum(recalls) / len(recalls)
        print(
            f"| {parser} | {edit:.3f} | {recall:.3f} | "
            f"{sum(secs) / len(secs):.2f} | {res['load_s']:.1f} | "
            f"{res['peak_rss_mb']:.0f} |"
        )

    print(
        "\nTrack B (ViDoRe V3 finance and computer science, arXiv; "
        "5 pages each; no gold)"
    )
    print(
        "| Parser | Docs | Chars per page | Tables found | s per page "
        "| Load s | Peak RSS MiB |"
    )
    print("|---|---|---|---|---|---|---|")
    for parser in TRACK_B_PARSERS:
        path = OUT / f"B_{parser}.json"
        if not path.exists():
            print(f"| {parser} | not run | | | | | |")
            continue
        res = json.loads(path.read_text())
        docs = res["docs"]
        pages = len(docs) * PAGES_PER_DOC
        chars = sum(len(d["text"]) for d in docs) / pages
        tables = sum(d["tables"] for d in docs)
        secs = sum(d["seconds"] for d in docs) / pages
        print(
            f"| {parser} | {len(docs)} | {chars:.0f} | {tables} | {secs:.2f} | "
            f"{res['load_s']:.1f} | {res['peak_rss_mb']:.0f} |"
        )


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "prepare":
        prepare()
    elif command == "run-all":
        run_all()
    elif command == "report":
        report()
    elif command == "worker":
        print(json.dumps(run_worker(sys.argv[2], sys.argv[3])))
    else:
        raise SystemExit(f"unknown command: {command}")
