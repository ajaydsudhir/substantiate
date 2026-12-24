from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import BaseModel

from substantiate.domain.budget import Budget, BudgetExceeded, Limits, Usage
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import (
    MalformedOutputError,
    Tier,
    TransientError,
    UnknownTierError,
)

MODELS = {
    Tier.CHEAP: ("fake/cheap-model",),
    Tier.STRONG: ("fake/strong-model",),
}
BUDGET = Budget(
    limits=Limits(
        max_tokens=10_000,
        max_cost_usd=Decimal("1"),
        max_calls=10,
        max_seconds=600,
    )
)


class Verdict(BaseModel):
    label: str
    reason: str


def make_client(
    *replies: str | Exception,
) -> tuple[StructuredClient, ScriptedCompleter]:
    completer = ScriptedCompleter(list(replies))
    return StructuredClient(completer=completer, models=MODELS), completer


def test_generate_returns_parsed_output_with_tier_model_and_usage() -> None:
    client, completer = make_client('{"label": "supports", "reason": "table says so"}')

    result = client.generate(
        prompt="Check the claim.", schema=Verdict, tier=Tier.CHEAP, budget=BUDGET
    )

    assert result.output == Verdict(label="supports", reason="table says so")
    assert result.model == "fake/cheap-model"
    assert result.usage.tokens == completer.default_usage.tokens
    assert result.usage.cost_usd == completer.default_usage.cost_usd
    assert result.usage.calls == 1
    assert result.budget.spent.calls == 1


def test_generate_sends_prompt_and_schema_to_the_tier_model() -> None:
    client, completer = make_client('{"label": "x", "reason": "y"}')

    client.generate(prompt="Hello.", schema=Verdict, tier=Tier.STRONG, budget=BUDGET)

    (call,) = completer.calls
    assert call.model == "fake/strong-model"
    assert call.prompt == "Hello."
    assert call.schema_name == "Verdict"


@pytest.mark.parametrize("reply", ["not json", '{"label": "supports"}'])
def test_reply_that_does_not_match_schema_raises(reply: str) -> None:
    client, _ = make_client(reply, reply, reply)  # every attempt is bad

    with pytest.raises(MalformedOutputError):
        client.generate(prompt="p", schema=Verdict, tier=Tier.CHEAP, budget=BUDGET)


def test_scripted_completer_fails_loudly_when_script_runs_out() -> None:
    completer = ScriptedCompleter([])

    with pytest.raises(RuntimeError, match="no scripted reply"):
        completer.complete(model="m", prompt="p", schema=Verdict, max_output_tokens=10)


def test_usage_in_fake_is_default_when_not_given() -> None:
    completer = ScriptedCompleter(['{"label": "a", "reason": "b"}'])

    raw = completer.complete(model="m", prompt="p", schema=Verdict, max_output_tokens=5)

    assert raw.usage == Usage(tokens=10, cost_usd=Decimal("0.001"))


def test_malformed_reply_is_retried_and_usage_sums_all_attempts() -> None:
    client, completer = make_client("not json", '{"label": "supports", "reason": "ok"}')

    result = client.generate(prompt="p", schema=Verdict, tier=Tier.CHEAP, budget=BUDGET)

    assert result.output.label == "supports"
    assert len(completer.calls) == 2
    assert result.usage.tokens == 20  # both attempts are paid for


def test_retry_gives_up_after_max_attempts_and_keeps_usage() -> None:
    client, completer = make_client("bad", "bad", "bad", '{"label": "x"}')
    client = StructuredClient(completer=completer, models=MODELS, max_attempts=3)

    with pytest.raises(MalformedOutputError) as excinfo:
        client.generate(prompt="p", schema=Verdict, tier=Tier.CHEAP, budget=BUDGET)

    assert len(completer.calls) == 3
    assert excinfo.value.usage.tokens == 30


def test_max_attempts_must_be_at_least_one() -> None:
    completer = ScriptedCompleter([])

    with pytest.raises(ValueError, match="max_attempts"):
        StructuredClient(completer=completer, models=MODELS, max_attempts=0)


def tight_budget(**overrides: object) -> Budget:
    values: dict[str, object] = {
        "max_tokens": 10_000,
        "max_cost_usd": Decimal("1"),
        "max_calls": 10,
        "max_seconds": 600,
    }
    values.update(overrides)
    return Budget(limits=Limits.model_validate(values))


def test_result_budget_records_the_call() -> None:
    client, _ = make_client('{"label": "a", "reason": "b"}')

    result = client.generate(prompt="p", schema=Verdict, tier=Tier.CHEAP, budget=BUDGET)

    assert result.budget.spent.calls == 1
    assert result.budget.spent.tokens == 10
    assert BUDGET.spent.calls == 0  # the input budget is not mutated


def test_call_is_refused_before_sending_when_budget_is_already_spent() -> None:
    client, completer = make_client('{"label": "a", "reason": "b"}')
    spent_out = tight_budget(max_calls=1)
    spent_out = spent_out.charge(Usage(calls=1))

    with pytest.raises(BudgetExceeded) as excinfo:
        client.generate(prompt="p", schema=Verdict, tier=Tier.CHEAP, budget=spent_out)

    assert excinfo.value.dimension == "calls"
    assert completer.calls == []  # nothing was sent


def test_actual_cost_over_the_limit_raises_after_the_call() -> None:
    completer = ScriptedCompleter(
        ['{"label": "a", "reason": "b"}'],
        default_usage=Usage(tokens=5, cost_usd=Decimal("0.02")),
    )
    client = StructuredClient(completer=completer, models=MODELS)

    with pytest.raises(BudgetExceeded) as excinfo:
        client.generate(
            prompt="p",
            schema=Verdict,
            tier=Tier.CHEAP,
            budget=tight_budget(max_cost_usd=Decimal("0.01")),
        )

    assert excinfo.value.dimension == "cost_usd"
    assert len(completer.calls) == 1


def test_every_retry_attempt_is_charged_against_the_budget() -> None:
    completer = ScriptedCompleter(["bad", "bad", '{"label": "a", "reason": "b"}'])
    client = StructuredClient(completer=completer, models=MODELS)

    result = client.generate(
        prompt="p",
        schema=Verdict,
        tier=Tier.CHEAP,
        budget=tight_budget(max_calls=3),
    )

    assert result.budget.spent.calls == 3
    assert result.budget.spent.tokens == 30


def test_retries_cannot_exceed_the_call_limit() -> None:
    completer = ScriptedCompleter(["bad", "bad", "bad"])
    client = StructuredClient(completer=completer, models=MODELS, max_attempts=3)

    with pytest.raises(BudgetExceeded) as excinfo:
        client.generate(
            prompt="p",
            schema=Verdict,
            tier=Tier.CHEAP,
            budget=tight_budget(max_calls=2),
        )

    assert excinfo.value.dimension == "calls"
    assert len(completer.calls) == 2  # the third attempt never leaves


@given(
    max_cost=st.decimals(
        min_value=Decimal("0.001"), max_value=Decimal("0.05"), places=3
    ),
    attempts=st.integers(min_value=1, max_value=3),
)
def test_returned_budget_never_exceeds_a_limit(
    max_cost: Decimal, attempts: int
) -> None:
    replies = ["bad"] * (attempts - 1) + ['{"label": "a", "reason": "b"}']
    completer = ScriptedCompleter(
        replies, default_usage=Usage(tokens=5, cost_usd=Decimal("0.004"))
    )
    client = StructuredClient(completer=completer, models=MODELS, max_attempts=3)
    budget = tight_budget(max_cost_usd=max_cost)

    try:
        result = client.generate(
            prompt="p", schema=Verdict, tier=Tier.CHEAP, budget=budget
        )
    except BudgetExceeded as error:
        assert error.dimension == "cost_usd"
        return
    assert result.budget.spent.cost_usd <= max_cost


def test_unknown_tier_raises_before_any_call() -> None:
    completer = ScriptedCompleter([])
    client = StructuredClient(completer=completer, models={Tier.CHEAP: ("m",)})

    with pytest.raises(UnknownTierError, match="strong"):
        client.generate(prompt="p", schema=Verdict, tier=Tier.STRONG, budget=BUDGET)

    assert completer.calls == []


def test_transient_failure_falls_back_to_next_model() -> None:
    completer = ScriptedCompleter(
        [TransientError("rate limited"), '{"label": "a", "reason": "b"}']
    )
    client = StructuredClient(
        completer=completer, models={Tier.STRONG: ("first/model", "second/model")}
    )

    result = client.generate(
        prompt="p", schema=Verdict, tier=Tier.STRONG, budget=BUDGET
    )

    assert result.model == "second/model"
    assert [call.model for call in completer.calls] == ["first/model", "second/model"]


def test_all_models_transient_raises_last_transient_error() -> None:
    completer = ScriptedCompleter([TransientError("one"), TransientError("two")])
    client = StructuredClient(completer=completer, models={Tier.STRONG: ("a", "b")})

    with pytest.raises(TransientError, match="two"):
        client.generate(prompt="p", schema=Verdict, tier=Tier.STRONG, budget=BUDGET)


def test_malformed_reply_does_not_fall_back_to_another_model() -> None:
    completer = ScriptedCompleter(["bad", "bad", "bad"])
    client = StructuredClient(
        completer=completer, models={Tier.STRONG: ("a", "b")}, max_attempts=3
    )

    with pytest.raises(MalformedOutputError):
        client.generate(prompt="p", schema=Verdict, tier=Tier.STRONG, budget=BUDGET)

    assert {call.model for call in completer.calls} == {"a"}


def test_images_reach_the_completer_and_are_counted_in_the_estimate() -> None:
    completer = ScriptedCompleter(['{"label": "a", "reason": "r"}'])
    client = StructuredClient(
        completer=completer,
        models={Tier.VISION: ["fake/vision"]},
    )

    client.generate(
        prompt="Describe.",
        schema=Verdict,
        tier=Tier.VISION,
        budget=BUDGET,
        images=(b"\x89PNG\r\n\x1a\nxx",),
    )

    assert completer.calls[0].image_count == 1


def test_malformed_reply_error_names_the_field_not_the_reply_text() -> None:
    import pytest
    from pydantic import BaseModel

    from substantiate.llm.client import parse_output
    from substantiate.llm.types import MalformedOutputError

    class Verdict(BaseModel):
        relationship_type: str

    with pytest.raises(MalformedOutputError) as caught:
        parse_output('{"relationship_type": 42, "secret": "reply body"}', Verdict)
    message = str(caught.value)
    assert "relationship_type" in message
    assert "reply body" not in message


def test_spend_before_a_transient_failure_is_kept_on_the_error() -> None:
    # Regression: the malformed attempt was billed, but the error lost its cost.
    client = StructuredClient(
        completer=ScriptedCompleter(["bad", TransientError("timeout")]),
        models={Tier.CHEAP: ("fake/cheap-model",)},
    )

    with pytest.raises(TransientError) as excinfo:
        client.generate(prompt="p", schema=Verdict, tier=Tier.CHEAP, budget=BUDGET)

    assert excinfo.value.usage.tokens == 10
    assert excinfo.value.budget is not None
    assert excinfo.value.budget.spent.tokens == 10


def test_spend_on_a_failed_model_is_added_to_the_fallback_result() -> None:
    # Regression: the fallback started from the caller's budget, so the first
    # model's spend was not counted.
    completer = ScriptedCompleter(
        ["bad", TransientError("timeout"), '{"label": "a", "reason": "b"}']
    )
    client = StructuredClient(
        completer=completer, models={Tier.STRONG: ("first/model", "second/model")}
    )

    result = client.generate(
        prompt="p", schema=Verdict, tier=Tier.STRONG, budget=BUDGET
    )

    assert result.model == "second/model"
    assert result.usage.tokens == 20
    assert result.budget.spent.tokens == 20
    assert result.budget.spent.calls == 2  # the transient failure was never billed


def test_call_that_crosses_the_cost_limit_keeps_its_cost_on_the_error() -> None:
    # Regression: the call that went over the limit was never recorded.
    tight = Budget(
        limits=Limits(
            max_tokens=10_000,
            max_cost_usd=Decimal("0.0005"),
            max_calls=10,
            max_seconds=600,
        )
    )
    client, _ = make_client('{"label": "a", "reason": "b"}')

    with pytest.raises(BudgetExceeded) as excinfo:
        client.generate(prompt="p", schema=Verdict, tier=Tier.CHEAP, budget=tight)

    assert excinfo.value.dimension == "cost_usd"
    assert excinfo.value.budget is not None
    assert excinfo.value.budget.spent.cost_usd == Decimal("0.001")
