"""Download benchmark files from Hugging Face into data/raw (git-ignored).

Scripts only: the data is never copied into the repository or into an image.
Re-running skips files already present and current, because the hub compares
each file's hash. Gated sets need a read token, taken from HF_TOKEN.

    uv run python -m substantiate.evaluation.download all
    uv run python -m substantiate.evaluation.download unidoc   # needs HF_TOKEN
"""

import argparse
import hashlib
import os
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path

import httpx
from huggingface_hub import snapshot_download


@dataclass(frozen=True)
class Spec:
    repo_id: str
    patterns: tuple[str, ...]
    gated: bool
    note: str
    revision: str | None = None  # a branch such as refs/convert/parquet


SPECS: dict[str, Spec] = {
    "vidore-finance": Spec(
        "vidore/vidore_v3_finance_en",
        ("queries/*", "qrels/*", "corpus/*", "documents_metadata/*"),
        gated=False,
        note="cc-by-4.0 annotations; corpus parquet includes page images (large)",
    ),
    "vidore-cs": Spec(
        "vidore/vidore_v3_computer_science",
        ("queries/*", "qrels/*", "corpus/*", "documents_metadata/*"),
        gated=False,
        note="cc-by-4.0 annotations; corpus parquet includes page images (large)",
    ),
    "unidoc": Spec(
        "Salesforce/UniDoc-Bench",
        ("data/*.parquet",),
        gated=True,
        note="CC BY-NC 4.0, GPT-4.1 terms; eval use only; page images not included",
    ),
    "mmdocrag": Spec(
        "MMDocIR/MMDocRAG",
        ("evaluation_15.jsonl",),
        gated=False,
        note="research use only (upstream); eval use only",
    ),
    "sciver": Spec(
        "chengyewang/SciVer",
        ("valset.json", "testset.json", "papers/*"),
        gated=False,
        note="cc-by-4.0; labels public in both splits; images not fetched (image-only)",
    ),
    "sciclaimeval": Spec(
        "alabnii/sciclaimeval-shared-task",
        (
            "data/dev_task1_release.json",
            "data/dev_task2_release.json",
            "data/tables/dev/*",
        ),
        gated=False,
        note="cc-by-4.0 dataset; samples carry their own licences (ADR 0007)",
    ),
    "musciclaims": Spec(
        "StonyBrookNLP/MuSciClaims",
        ("test_set.jsonl",),
        gated=False,
        note="no licence tag; out of domain; not used in calibration (ADR 0007)",
    ),
    "hotpotqa": Spec(
        "hotpotqa/hotpot_qa",
        ("distractor/validation/*",),
        gated=False,
        note="cc-by-sa-4.0; out of domain; parquet from the converted branch",
        revision="refs/convert/parquet",
    ),
    "feverous": Spec(
        "fever/feverous",
        ("default/validation/*",),
        gated=False,
        note="cc-by-sa-3.0 (card); annotations follow Wikipedia terms too",
        revision="refs/convert/parquet",
    ),
    "labbench": Spec(
        "futurehouse/lab-bench",
        ("FigQA/*", "TableQA/*"),
        gated=False,
        note="cc-by-sa-4.0; public part is about 80%; canary strings",
    ),
    "chartqapro": Spec(
        "ahmed-masry/ChartQAPro",
        ("data/*",),
        gated=False,
        note="mit (card); chart images stored in the parquet; out of domain",
    ),
    "wikicontradict": Spec(
        "ibm-research/Wikipedia_contradict_benchmark",
        ("WikiContradict_dataset_v1_rag_qa.csv",),
        gated=False,
        note="MIT per dataset card; one CSV of 253 rows (moved from ibm/)",
    ),
    "hoh": Spec(
        "russwest404/HoH-QAs",
        ("hoh_qas_240601_241201.parquet",),
        gated=False,
        note="apache-2.0 (card); Wikipedia text, CC BY-SA 4.0; out of domain",
    ),
}

# Google Sheets exported as CSV. A sheet is live, so each download records a
# SHA-256 snapshot next to the file: the snapshot is what the evaluation cites.
SHEETS: dict[str, tuple[str, str]] = {
    # sheet id from freshllms/freshqa README, "FreshQA April 21, 2026"
    "freshqa": (
        "1_8mi-yuK30mvoDJu1KQXD6ODem7MKMcIgVAwDSzJkjM",
        "no data licence; maintainers ask for corrections by comment or email",
    ),
}

# Archives outside Hugging Face. SciFact's Hugging Face copy is a loading script,
# so its JSONL files come from the release archive that the repository's
# download script uses. Only the named members are extracted.
RAW_ARCHIVES: dict[str, tuple[str, tuple[str, ...]]] = {
    "scifact": (
        "https://scifact.s3-us-west-2.amazonaws.com/release/latest/data.tar.gz",
        ("corpus.jsonl", "claims_train.jsonl", "claims_dev.jsonl"),
    ),
    "qasper": (
        "https://qasper-dataset.s3.us-west-2.amazonaws.com/qasper-train-dev-v0.3.tgz",
        ("qasper-train-v0.3.json", "qasper-dev-v0.3.json"),
    ),
}


class MissingTokenError(Exception):
    """A gated dataset was requested without a read token."""


class SnapshotIntegrityError(Exception):
    """A snapshot file changed on disk, or upstream changed a file already recorded."""


MANIFEST = "SHA256SUMS"
_HUB_CACHE = ".cache"


def download(name: str, *, data_root: Path, token: str | None) -> Path:
    """Fetch a hub dataset and record a SHA-256 manifest of its files.

    On a rerun, every recorded file must still match its hash before the hub is
    asked again, and the hub's copy must match the recorded hashes afterwards.
    A mismatch raises SnapshotIntegrityError; delete the folder to take a new snapshot.
    """
    spec = SPECS[name]
    if spec.gated and not token:
        raise MissingTokenError(f"{name} is gated: set HF_TOKEN to a read token")
    target = data_root / name
    recorded = _manifest(target)
    for rel, digest in recorded.items():
        path = target / rel
        if path.exists() and _sha256_file(path) != digest:
            raise SnapshotIntegrityError(
                f"{name}: {rel} changed on disk; delete {target} to download it again"
            )
    snapshot_download(
        spec.repo_id,
        repo_type="dataset",
        allow_patterns=list(spec.patterns),
        local_dir=target,
        token=token,
        revision=spec.revision,
    )
    digests = _tree_hashes(target)
    for rel, digest in recorded.items():
        if digests.get(rel) != digest:
            raise SnapshotIntegrityError(
                f"{name}: {rel} differs from the recorded snapshot (upstream changed "
                f"or file missing); delete {target} to take a new snapshot"
            )
    lines = "".join(f"{digest}  {rel}\n" for rel, digest in sorted(digests.items()))
    target.mkdir(parents=True, exist_ok=True)
    _write_atomic(target / MANIFEST, lines.encode("utf-8"))
    return target


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _tree_hashes(target: Path) -> dict[str, str]:
    """SHA-256 of every file under target, by relative path. The hub's cache folder
    and the manifest are not data, so they are skipped."""
    found: dict[str, str] = {}
    if not target.exists():
        return found
    for path in sorted(target.rglob("*")):
        rel = path.relative_to(target)
        if not path.is_file() or _HUB_CACHE in rel.parts or rel.name == MANIFEST:
            continue
        found[rel.as_posix()] = _sha256_file(path)
    return found


def _write_atomic(path: Path, data: bytes) -> None:
    """Write beside the target, then rename: a crash never leaves a partial file."""
    part = path.with_name(path.name + ".part")
    part.write_bytes(data)
    os.replace(part, path)


def _manifest(target: Path) -> dict[str, str]:
    """leaf name -> SHA-256 recorded when the member was extracted."""
    path = target / MANIFEST
    if not path.exists():
        return {}
    rows = (line.split(maxsplit=1) for line in path.read_text("utf-8").splitlines())
    return {leaf: digest for digest, leaf in rows if len(digest) == 64}


def _intact(target: Path, members: tuple[str, ...]) -> bool:
    """True when every member is on disk and still matches its recorded hash."""
    recorded = _manifest(target)
    for member in members:
        path = target / member
        if member not in recorded or not path.exists():
            return False
        if hashlib.sha256(path.read_bytes()).hexdigest() != recorded[member]:
            return False
    return True


def download_raw(name: str, *, data_root: Path) -> Path:
    """Fetch and unpack a release archive. Members whose hash still matches the
    manifest are kept; anything else is extracted again."""
    url, members = RAW_ARCHIVES[name]
    target = data_root / name
    target.mkdir(parents=True, exist_ok=True)
    if _intact(target, members):
        return target
    extracted: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory() as scratch:
        archive = Path(scratch) / "data.tar.gz"
        with httpx.stream("GET", url, follow_redirects=True, timeout=120.0) as r:
            r.raise_for_status()
            with archive.open("wb") as out:
                for chunk in r.iter_bytes():
                    out.write(chunk)
        wanted = set(members)
        with tarfile.open(archive, "r:gz") as tar:
            for member in tar.getmembers():
                # Match by exact basename; never write a path taken from the archive.
                leaf = Path(member.name).name
                if member.isfile() and leaf in wanted:
                    source = tar.extractfile(member)
                    assert source is not None
                    extracted[leaf] = source.read()
    missing = wanted - extracted.keys()
    if missing:
        raise RuntimeError(f"{name}: archive lacks {sorted(missing)}")
    for leaf, data in extracted.items():
        _write_atomic(target / leaf, data)
    # The manifest is written last: a crash before it forces a fresh extraction.
    lines = "".join(
        f"{hashlib.sha256(extracted[leaf]).hexdigest()}  {leaf}\n"
        for leaf in sorted(extracted)
    )
    _write_atomic(target / MANIFEST, lines.encode("utf-8"))
    return target


class SheetError(Exception):
    """A sheet export returned HTML, not CSV. The sheet is probably not shared."""


def download_sheet(name: str, *, data_root: Path) -> Path:
    """Export a Google Sheet as CSV, once. An existing snapshot is kept, so a
    re-run cannot change the data under a finished evaluation. Delete the folder to
    take a new snapshot."""
    sheet_id, _note = SHEETS[name]
    target = data_root / name
    target.mkdir(parents=True, exist_ok=True)
    snapshot = target / f"{name}.csv"
    if snapshot.exists():
        return target
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv"
    response = httpx.get(url, follow_redirects=True, timeout=120.0)
    response.raise_for_status()
    body = response.content
    if body.lstrip().startswith(b"<"):
        raise SheetError(f"{name}: got HTML, not CSV; share the sheet for viewing")
    digest = hashlib.sha256(body).hexdigest()
    _write_atomic(snapshot, body)
    _write_atomic(
        target / "SNAPSHOT.txt",
        f"sheet {sheet_id}\nsha256 {digest}\n".encode(),
    )
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download benchmark data.")
    parser.add_argument(
        "names", nargs="+", choices=[*SPECS, *RAW_ARCHIVES, *SHEETS, "all"]
    )
    parser.add_argument("--root", type=Path, default=Path("data/raw"))
    args = parser.parse_args(argv)
    names = [*SPECS, *RAW_ARCHIVES, *SHEETS] if "all" in args.names else args.names
    token = os.environ.get("HF_TOKEN") or None
    status = 0
    for name in names:
        if name in RAW_ARCHIVES:
            print(f"{name}: {download_raw(name, data_root=args.root)}")
            continue
        if name in SHEETS:
            try:
                print(f"{name}: {download_sheet(name, data_root=args.root)}")
            except SheetError as error:
                print(f"{name}: {error}")
                status = 2
            continue
        try:
            path = download(name, data_root=args.root, token=token)
            print(f"{name}: {path}")
        except MissingTokenError as error:
            print(f"{name}: skipped, {error}")
            if name in args.names:
                status = 2
        except SnapshotIntegrityError as error:
            print(f"{name}: {error}")
            status = 2
    return status


if __name__ == "__main__":
    raise SystemExit(main())
