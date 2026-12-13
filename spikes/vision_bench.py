"""Compare two vision models on 20 tables, 20 figures and 20 ChartQAPro charts.

Run it with `uv run python spikes/vision_bench.py`. With no flag it only
prints what it would do: no download, no API call, no cost. Add `--run` to
download the samples and call every model whose key is set. Only run that
when you intend to spend (see section 4 of docs/plan.md).

Tables and figures come from SciClaimEval dev task 1 (claims labelled
Supported or Refuted). Only items with use_context "no" are used, so the image
alone is enough to judge the claim. Charts come from ChartQAPro (MIT), single
answer questions only.

Scoring: claim accuracy is automatic against the gold label. Chart answers use
relaxed match (5 percent numeric tolerance, or equal after normalising), which
is a rough proxy, so every chart row also needs a hand check (column
`hand_check`, left empty by the script).
"""

import argparse
import base64
import csv
import json
import os
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import litellm
import pyarrow.parquet as pq
from huggingface_hub import hf_hub_download
from pydantic import BaseModel

SEED = 0
PER_SOURCE = 20
OUT = Path(__file__).with_name("vision_results.csv")
SCICLAIM_REPO = "alabnii/sciclaimeval-shared-task"
CHARTQA_REPO = "ahmed-masry/ChartQAPro"
CHARTQA_FILE = "data/test-00000-of-00001.parquet"

# Model strings are LiteLLM names. The Qwen id is taken from DeepInfra's public
# model list (Qwen/Qwen3-VL-8B-Instruct) and must be re-checked on its price page
# before the paid run.
MODELS: dict[str, tuple[str, str]] = {
    "gemini-2.5-flash-lite": ("gemini/gemini-2.5-flash-lite", "GEMINI_API_KEY"),
    "qwen3-vl-8b": ("deepinfra/Qwen/Qwen3-VL-8B-Instruct", "DEEPINFRA_API_KEY"),
}


class Verdict(BaseModel):
    label: Literal["Supported", "Refuted"]


class Answer(BaseModel):
    answer: str


@dataclass(frozen=True)
class Item:
    source: str  # "table", "figure" or "chart"
    item_id: str
    image: bytes
    prompt: str
    gold: str
    schema: type[BaseModel]


def load_sciclaim(evi_type: str, rng: random.Random) -> list[Item]:
    path = hf_hub_download(
        SCICLAIM_REPO, "data/dev_task1_release.json", repo_type="dataset"
    )
    rows = [
        r
        for r in json.loads(Path(path).read_text())
        if r["evi_type"] == evi_type and r["use_context"] == "no"
    ]
    items = []
    for row in rng.sample(rows, PER_SOURCE):
        image_path = hf_hub_download(
            SCICLAIM_REPO, f"data/{row['evi_path']}", repo_type="dataset"
        )
        prompt = (
            'Check the claim against the image. Reply with JSON {"label": "Supported"} '
            f'or {{"label": "Refuted"}}.\nClaim: {row["claim"]}'
        )
        items.append(
            Item(
                evi_type,
                row["claim_id"],
                Path(image_path).read_bytes(),
                prompt,
                row["label"],
                Verdict,
            )
        )
    return items


def load_chartqapro(rng: random.Random) -> list[Item]:
    path = hf_hub_download(CHARTQA_REPO, CHARTQA_FILE, repo_type="dataset")
    table = pq.read_table(path, columns=["Question", "Answer", "image"]).to_pylist()
    rows = [r for r in table if len(r["Answer"]) == 1]
    items = []
    for i, row in enumerate(rng.sample(rows, PER_SOURCE)):
        question = row["Question"][0]
        prompt = (
            'Answer from the chart only. Reply with JSON {"answer": "..."}.\n'
            f"Question: {question}"
        )
        items.append(
            Item(
                "chart", str(i), row["image"]["bytes"], prompt, row["Answer"][0], Answer
            )
        )
    return items


def relaxed_match(prediction: str, gold: str) -> bool:
    def clean(text: str) -> str:
        return text.strip().lower().replace(",", "").replace("%", "").replace("$", "")

    p, g = clean(prediction), clean(gold)
    try:
        return abs(float(p) - float(g)) <= 0.05 * abs(float(g))
    except ValueError:
        return p == g


def image_mime(data: bytes) -> str:
    """Return the MIME type from the file signature; fail on anything unknown."""
    signatures = {
        b"\x89PNG\r\n\x1a\n": "image/png",
        b"\xff\xd8\xff": "image/jpeg",
        b"GIF8": "image/gif",
    }
    for signature, mime in signatures.items():
        if data.startswith(signature):
            return mime
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    raise ValueError("unknown image format; add its signature to image_mime")


def ask(model: str, item: Item) -> tuple[str, float, int, int]:
    data_uri = (
        f"data:{image_mime(item.image)};base64," + base64.b64encode(item.image).decode()
    )
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": item.prompt},
                {"type": "image_url", "image_url": {"url": data_uri}},
            ],
        }
    ]
    response = litellm.completion(
        model=model, messages=messages, response_format=item.schema, max_tokens=1024
    )
    if not isinstance(response, litellm.ModelResponse):
        raise TypeError(f"unexpected response type: {type(response).__name__}")
    content = response.choices[0].message.content
    if content is None:
        raise ValueError("empty reply")
    if item.schema is Verdict:
        prediction = Verdict.model_validate_json(content).label
    else:
        prediction = Answer.model_validate_json(content).answer
    # LiteLLM declares usage as optional, and ty cannot see it on ModelResponse.
    usage = getattr(response, "usage", None)
    if usage is None:
        raise ValueError("reply has no usage counts")
    cost = litellm.completion_cost(completion_response=response)
    return prediction, cost, usage.prompt_tokens, usage.completion_tokens


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--run", action="store_true", help="download samples and call the models"
    )
    args = parser.parse_args()

    active = {
        name: model for name, (model, key) in MODELS.items() if os.environ.get(key)
    }
    for name, (model, key) in MODELS.items():
        state = "will be called" if name in active else f"skipped, {key} not set"
        print(f"{name}: {model} ({state})")
    print(f"samples: {PER_SOURCE} per source (tables, figures, charts), seed {SEED}")
    if not args.run:
        print("dry run: nothing downloaded, nothing called. Add --run to execute.")
        return
    if not active:
        print("no key set: nothing to run")
        return

    rng = random.Random(SEED)
    items = (
        load_sciclaim("table", rng)
        + load_sciclaim("figure", rng)
        + load_chartqapro(rng)
    )
    fields = [
        "source",
        "item_id",
        "model",
        "gold",
        "prediction",
        "auto_correct",
        "hand_check",
        "input_tokens",
        "output_tokens",
        "cost_usd",
        "error",
    ]
    with OUT.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for name, model in active.items():
            for item in items:
                row = {
                    "source": item.source,
                    "item_id": item.item_id,
                    "model": name,
                    "gold": item.gold,
                    "hand_check": "",
                }
                try:
                    prediction, cost, tokens_in, tokens_out = ask(model, item)
                except Exception as error:  # record the failure, do not hide it
                    row.update(error=f"{type(error).__name__}: {error}")
                else:
                    row.update(
                        prediction=prediction,
                        input_tokens=tokens_in,
                        output_tokens=tokens_out,
                        cost_usd=f"{cost:.6f}",
                    )
                    if item.source == "chart":
                        row["auto_correct"] = relaxed_match(prediction, item.gold)
                    else:
                        row["auto_correct"] = prediction == item.gold
                writer.writerow(row)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
