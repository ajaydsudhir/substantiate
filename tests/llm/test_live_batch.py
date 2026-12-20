"""Live test: submit one OpenAI batch. Costs money; run only on purpose.

Run: `uv run pytest -m live tests/llm/test_live_batch.py`. Skipped when
OPENAI_API_KEY is missing. The test does not wait for completion (batches can
take up to 24 hours). It checks that the file upload and batch creation
succeed and that the batch can be retrieved.
"""

import os

import pytest
from pydantic import BaseModel

from substantiate.llm import batch
from substantiate.llm.batch import BatchItem

pytestmark = pytest.mark.live


class Verdict(BaseModel):
    label: str


@pytest.mark.skipif(
    not os.environ.get("OPENAI_API_KEY"), reason="OPENAI_API_KEY not set"
)
def test_submit_and_retrieve_one_batch() -> None:
    item = BatchItem(
        custom_id="live-1",
        model="openai/gpt-6-luna",
        prompt="Reply with label supports.",
        schema=Verdict,
        max_output_tokens=50,
    )

    batch_id = batch.submit([item])
    status = batch.retrieve_status(batch_id)

    assert batch_id
    assert status in {"validating", "in_progress", "finalizing", "completed"}
