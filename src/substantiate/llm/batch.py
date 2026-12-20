"""Batch submission through the OpenAI Batch API, called via LiteLLM.

Batch calls are half price on most providers and suit evaluation runs that do
not need an answer at once. LiteLLM's `create_batch` in the pinned version
accepts OpenAI-style providers only, so this helper covers OpenAI. Anthropic
Message Batches are not covered and are deferred to the judge step (plan
commit 83).

Cost is priced at the normal rate. The batch discount is not applied, so the
figure is an upper bound until the discount is verified on a live batch.
"""

import json
from dataclasses import dataclass
from decimal import Decimal

import litellm
from pydantic import BaseModel

from substantiate.domain.budget import Usage
from substantiate.llm.types import LLMError, RawCompletion

ENDPOINT = "/v1/chat/completions"


@dataclass(frozen=True)
class BatchItem:
    custom_id: str
    model: str  # LiteLLM id, for example "openai/gpt-6-luna"
    prompt: str
    schema: type[BaseModel]
    max_output_tokens: int


@dataclass(frozen=True)
class BatchOutcome:
    custom_id: str
    completion: RawCompletion | None
    error: str | None


def _provider_model(model: str) -> str:
    provider, _, name = model.partition("/")
    if provider != "openai" or not name:
        raise LLMError(f"batch helper supports openai models only, got {model}")
    return name


def build_jsonl(items: list[BatchItem]) -> bytes:
    """One request per line, in the OpenAI batch input format."""
    lines = []
    for item in items:
        body = {
            "model": _provider_model(item.model),
            "messages": [{"role": "user", "content": item.prompt}],
            "max_completion_tokens": item.max_output_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": item.schema.__name__,
                    "schema": item.schema.model_json_schema(),
                },
            },
        }
        lines.append(
            json.dumps(
                {
                    "custom_id": item.custom_id,
                    "method": "POST",
                    "url": ENDPOINT,
                    "body": body,
                }
            )
        )
    return ("\n".join(lines) + "\n").encode("utf-8")


def parse_output_lines(text: str, models: dict[str, str]) -> list[BatchOutcome]:
    """Read the batch output file. `models` maps custom_id to its LiteLLM model id."""
    outcomes: list[BatchOutcome] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        custom_id = record["custom_id"]
        response = record.get("response")
        if record.get("error") or not response or response["status_code"] != 200:
            outcomes.append(
                BatchOutcome(
                    custom_id=custom_id,
                    completion=None,
                    error=json.dumps(record.get("error") or response),
                )
            )
            continue
        body = response["body"]
        message = body["choices"][0]["message"]["content"] or ""
        usage = body["usage"]
        cost = litellm.cost_per_token(
            model=_provider_model(models[custom_id]),
            prompt_tokens=usage["prompt_tokens"],
            completion_tokens=usage["completion_tokens"],
        )
        outcomes.append(
            BatchOutcome(
                custom_id=custom_id,
                completion=RawCompletion(
                    text=message,
                    usage=Usage(
                        tokens=usage["total_tokens"],
                        cost_usd=Decimal(str(sum(cost))),
                        calls=1,
                    ),
                ),
                error=None,
            )
        )
    return outcomes


def submit(items: list[BatchItem]) -> str:
    """Upload the requests and create a batch. Returns the batch id."""
    uploaded = litellm.create_file(
        file=("batch.jsonl", build_jsonl(items)),
        purpose="batch",
        custom_llm_provider="openai",
    )
    batch = litellm.create_batch(
        completion_window="24h",
        endpoint=ENDPOINT,
        input_file_id=uploaded.id,
        custom_llm_provider="openai",
    )
    return batch.id


def retrieve_status(batch_id: str) -> str:
    batch = litellm.retrieve_batch(batch_id=batch_id, custom_llm_provider="openai")
    return batch.status


def fetch_output_text(batch_id: str) -> str | None:
    """Return the output file text once the batch has completed, else None."""
    batch = litellm.retrieve_batch(batch_id=batch_id, custom_llm_provider="openai")
    if batch.status != "completed" or not batch.output_file_id:
        return None
    content = litellm.file_content(
        file_id=batch.output_file_id, custom_llm_provider="openai"
    )
    return content.text
