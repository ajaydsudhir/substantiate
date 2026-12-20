from decimal import Decimal

from pydantic import BaseModel
from structlog.testing import capture_logs

from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier


class Verdict(BaseModel):
    label: str


BUDGET = Budget(
    limits=Limits(
        max_tokens=10_000, max_cost_usd=Decimal("1"), max_calls=10, max_seconds=600
    )
)


def test_each_attempt_logs_tier_model_tokens_and_cost() -> None:
    completer = ScriptedCompleter(
        ["bad", '{"label": "a"}'],
        default_usage=Usage(tokens=12, cost_usd=Decimal("0.0034")),
    )
    client = StructuredClient(completer=completer, models={Tier.CHEAP: ("m/x",)})

    with capture_logs() as logs:
        client.generate(prompt="p", schema=Verdict, tier=Tier.CHEAP, budget=BUDGET)

    attempts = [entry for entry in logs if entry["event"] == "llm_attempt"]
    assert len(attempts) == 2  # the malformed attempt is logged too
    assert attempts[0]["tier"] == "cheap"
    assert attempts[0]["model"] == "m/x"
    assert attempts[0]["tokens"] == 12
    assert attempts[0]["cost_usd"] == "0.0034"
    assert attempts[0]["log_level"] == "info"
