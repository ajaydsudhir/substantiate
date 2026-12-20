"""Download benchmark files from Hugging Face into data/raw (git-ignored).

Scripts only: the data is never copied into the repository or into an image.
Re-running skips files already present and current, because the hub compares
each file's hash. Gated sets need a read token, taken from HF_TOKEN.

    uv run python -m substantiate.evaluation.download all
    uv run python -m substantiate.evaluation.download unidoc   # needs HF_TOKEN
"""

import argparse
import os
from dataclasses import dataclass
from pathlib import Path

from huggingface_hub import snapshot_download


@dataclass(frozen=True)
class Spec:
    repo_id: str
    patterns: tuple[str, ...]
    gated: bool
    note: str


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
}


class MissingTokenError(Exception):
    """A gated dataset was requested without a read token."""


def download(name: str, *, data_root: Path, token: str | None) -> Path:
    spec = SPECS[name]
    if spec.gated and not token:
        raise MissingTokenError(f"{name} is gated: set HF_TOKEN to a read token")
    target = data_root / name
    snapshot_download(
        spec.repo_id,
        repo_type="dataset",
        allow_patterns=list(spec.patterns),
        local_dir=target,
        token=token,
    )
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download benchmark data.")
    parser.add_argument("names", nargs="+", choices=[*SPECS, "all"])
    parser.add_argument("--root", type=Path, default=Path("data/raw"))
    args = parser.parse_args(argv)
    names = list(SPECS) if "all" in args.names else args.names
    token = os.environ.get("HF_TOKEN") or None
    status = 0
    for name in names:
        try:
            path = download(name, data_root=args.root, token=token)
            print(f"{name}: {path}")
        except MissingTokenError as error:
            print(f"{name}: skipped, {error}")
            if name in args.names:
                status = 2
    return status


if __name__ == "__main__":
    raise SystemExit(main())
