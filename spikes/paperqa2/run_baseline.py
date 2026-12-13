"""PaperQA2 as an external reference baseline on QASPER questions (plan step 39).

This script runs in its own environment (spikes/paperqa2/pyproject.toml). Nothing
in src/ imports it or paperqa.

Run from the repository root:

    uv run --project spikes/paperqa2 python spikes/paperqa2/run_baseline.py

With no flag it is a dry run: it prints the plan and the keys it would use, and
downloads nothing. Add --run to download QASPER and make paid calls. Paid calls
use the LLM (ANTHROPIC_API_KEY) and the embedding model (OPENAI_API_KEY). The
run stops before a question once the total cost reaches TOTAL_CAP_USD, so the
last question can overshoot the cap by its own cost.

The gap-set candidates (plan step 39) are not drafted yet (commits 199 and 200),
so this run covers QASPER only and says so in its output.
"""

import argparse
import asyncio
import csv
import json
import os
import random
import tarfile
import time
import urllib.request
from pathlib import Path

from paperqa.agents.main import agent_query
from paperqa.settings import AgentSettings, IndexSettings, Settings

HERE = Path(__file__).parent
DATA = HERE.parents[1] / "data" / "raw" / "qasper"  # git-ignored (data/raw/)
PAPERS = DATA / "papers_selected"
INDEX = DATA / "index"
OUT = HERE / "results.csv"

QASPER_URL = (
    "https://qasper-dataset.s3.us-west-2.amazonaws.com/qasper-train-dev-v0.3.tgz"
)
DEV_FILE = "qasper-dev-v0.3.json"
N_QUESTIONS = 10
SEED = 0

LLM = "anthropic/claude-haiku-5-5"  # same family as the project's strong tier
EMBEDDING = "text-embedding-3-small"  # OpenAI; Anthropic offers no embedding model
KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY")
TOTAL_CAP_USD = 5.0  # project default for a baseline run; change it only on purpose

FIELDS = [
    "paper_id",
    "question",
    "gold",
    "answer",
    "status",
    "has_successful_answer",
    "contexts",
    "prompt_tokens",
    "completion_tokens",
    "cost_usd",
    "seconds",
    "error",
]


def fetch_dev() -> dict:
    DATA.mkdir(parents=True, exist_ok=True)
    archive = DATA / QASPER_URL.rsplit("/", 1)[1]
    if not archive.exists():
        urllib.request.urlretrieve(QASPER_URL, archive)
    with tarfile.open(archive) as tar:
        member = next(m for m in tar.getmembers() if m.name.endswith(DEV_FILE))
        extracted = tar.extractfile(member)
        if extracted is None:
            raise FileNotFoundError(f"{DEV_FILE} is not a regular file in the archive")
        return json.loads(extracted.read().decode("utf-8"))


def gold_answer(qa: dict) -> str:
    """Return the first annotator's answer, or an empty string if there is none."""
    for annotation in qa["answers"]:
        answer = annotation["answer"]
        if answer["unanswerable"]:
            return "unanswerable"
        if answer["yes_no"] is not None:
            return "yes" if answer["yes_no"] else "no"
        if answer["free_form_answer"]:
            return answer["free_form_answer"]
        if answer["extractive_spans"]:
            return "; ".join(answer["extractive_spans"])
    return ""


def select_questions(dev: dict) -> list[tuple[str, str, str]]:
    """Seeded sample of (paper_id, question, gold) with an answerable gold answer."""
    pool = [
        (paper_id, qa["question"], gold)
        for paper_id, paper in sorted(dev.items())
        for qa in paper["qas"]
        if (gold := gold_answer(qa)) and gold != "unanswerable"
    ]
    return random.Random(SEED).sample(pool, N_QUESTIONS)


def paper_text(paper: dict) -> str:
    parts = [paper["title"], "", "Abstract", paper["abstract"]]
    for section in paper["full_text"]:
        parts += ["", section["section_name"], *section["paragraphs"]]
    return "\n".join(parts)


def write_papers(dev: dict, paper_ids: set[str]) -> None:
    PAPERS.mkdir(parents=True, exist_ok=True)
    for paper_id in sorted(paper_ids):
        (PAPERS / f"{paper_id}.txt").write_text(
            paper_text(dev[paper_id]), encoding="utf-8"
        )


def make_settings() -> Settings:
    return Settings(
        llm=LLM,
        summary_llm=LLM,
        embedding=EMBEDDING,
        agent=AgentSettings(
            agent_llm=LLM,
            index=IndexSettings(
                paper_directory=str(PAPERS), index_directory=str(INDEX)
            ),
        ),
    )


async def run(questions: list[tuple[str, str, str]]) -> list[dict]:
    settings = make_settings()
    rows: list[dict] = []
    spent = 0.0
    for paper_id, question, gold in questions:
        row = {"paper_id": paper_id, "question": question, "gold": gold, "error": ""}
        if spent >= TOTAL_CAP_USD:
            row["error"] = f"not run: total cap {TOTAL_CAP_USD} USD reached"
            rows.append(row)
            continue
        start = time.monotonic()
        try:
            response = await agent_query(question, settings)
        except (
            Exception
        ) as error:  # the baseline records failures; it does not hide them
            row["error"] = f"{type(error).__name__}: {error}"
        else:
            session = response.session
            tokens = session.token_counts.values()
            spent += session.cost
            row.update(
                answer=session.answer,
                status=str(response.status),
                has_successful_answer=session.has_successful_answer,
                contexts=len(session.contexts),
                prompt_tokens=sum(pair[0] for pair in tokens),
                completion_tokens=sum(pair[1] for pair in tokens),
                cost_usd=round(session.cost, 6),
                seconds=round(time.monotonic() - start, 1),
            )
        rows.append(row)
        outcome = row["error"] or "none"
        print(f"{paper_id}: cost {row.get('cost_usd', 0)} USD, error: {outcome}")
    print(f"total cost: {round(spent, 6)} USD")
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--run", action="store_true", help="download QASPER and call paid APIs"
    )
    args = parser.parse_args()

    for key in KEYS:
        print(f"{key}: {'set' if os.environ.get(key) else 'not set'}")
    print(f"llm: {LLM}, embedding: {EMBEDDING}, questions: {N_QUESTIONS}, seed: {SEED}")
    print(f"total cost cap: {TOTAL_CAP_USD} USD")
    print("gap-set candidates: not drafted yet (commits 199 and 200); skipped")
    if not args.run:
        print("dry run: nothing downloaded, nothing called. Add --run to execute.")
        return
    missing = [key for key in KEYS if not os.environ.get(key)]
    if missing:
        raise SystemExit(f"missing keys: {', '.join(missing)}. Nothing was run.")

    dev = fetch_dev()
    questions = select_questions(dev)
    write_papers(dev, {paper_id for paper_id, _, _ in questions})
    rows = asyncio.run(run(questions))

    with OUT.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
