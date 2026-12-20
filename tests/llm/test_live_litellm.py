"""Live test: one real call per configured provider. Costs money.

Run only on purpose: `uv run pytest -m live tests/llm/test_live_litellm.py`.
Skipped when the provider key is missing.
"""

import os
from decimal import Decimal
from typing import Literal

import pytest
from pydantic import BaseModel

from substantiate.llm.litellm_completer import LiteLLMCompleter

pytestmark = pytest.mark.live


class Verdict(BaseModel):
    label: Literal["supports", "contradicts", "insufficient"]
    reason: str


PROMPT = (
    "Decide whether the passage supports the claim.\n"
    "Claim: The RTX 4050 Laptop GPU has at least 6 GB of memory.\n"
    "Passage: NVIDIA GeForce RTX 4050 Laptop GPU: memory 6141 MiB (GDDR6).\n"
    "Answer with the label and a one-sentence reason."
)


@pytest.mark.skipif(
    not os.environ.get("ANTHROPIC_API_KEY"), reason="ANTHROPIC_API_KEY not set"
)
def test_anthropic_returns_schema_valid_output_with_cost() -> None:
    raw = LiteLLMCompleter().complete(
        model="anthropic/claude-haiku-5-5",
        prompt=PROMPT,
        schema=Verdict,
        max_output_tokens=300,
    )

    verdict = Verdict.model_validate_json(raw.text)
    assert verdict.label == "supports"
    assert raw.usage.cost_usd > Decimal(0)
    assert raw.usage.tokens > 0
