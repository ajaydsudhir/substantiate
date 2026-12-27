from decimal import Decimal
from uuid import uuid4

import pytest

from substantiate.domain.budget import Limits
from substantiate.domain.enums import QueryType
from substantiate.domain.investigation import Stage
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import LLMError, Tier
from substantiate.orchestration.intake import decompose_node, interpret_node
from substantiate.orchestration.state import initial_state

CHEAP = ("openai/gpt-6-luna",)
QUERY = "Which of tool X and tool Y supports JSON output?"


def _state():
    return initial_state(
        investigation_id=uuid4(),
        session_id=uuid4(),
        query=QUERY,
        limits=Limits(
            max_tokens=100_000,
            max_cost_usd=Decimal("10"),
            max_calls=100,
            max_seconds=1000.0,
        ),
        iteration_limit=2,
    )


def _client(replies) -> tuple[StructuredClient, ScriptedCompleter]:
    completer = ScriptedCompleter(replies)
    return (
        StructuredClient(completer=completer, models={Tier.CHEAP: CHEAP}),
        completer,
    )


INTERPRET_REPLY = (
    '{"query_type": "comparison", "rationale": "asks which of two is better"}'
)
DECOMPOSE_REPLY = (
    '{"questions": [{"question": "Tool X supports JSON output", '
    '"claim_type": "capability"},'
    ' {"question": "Tool Y supports JSON output", "claim_type": "capability"}]}'
)


def test_interpret_sets_the_query_type_and_logs_a_trace_event() -> None:
    client, _ = _client([INTERPRET_REPLY])
    update = interpret_node(client)(_state())

    assert update["query_type"] is QueryType.COMPARISON
    assert update["spent"].calls == 1
    (event,) = update["trace"]
    assert event.stage is Stage.INTERPRET
    assert event.decision == {"query_type": "comparison"}


def test_decompose_turns_the_reply_into_claims_with_the_type_requirement() -> None:
    state = _state()
    state["query_type"] = QueryType.COMPARISON
    client, _ = _client([DECOMPOSE_REPLY])
    update = decompose_node(client)(state)

    claims = update["claims"]
    assert [c.claim_type for c in claims] == ["capability", "capability"]
    # A comparison needs two independent sources (verification.interpret).
    assert all(c.required_evidence.min_independent_sources == 2 for c in claims)
    assert all(c.investigation_id == state["investigation_id"] for c in claims)
    assert update["trace"][0].stage is Stage.DECOMPOSE


def test_intake_uses_the_cheap_tier() -> None:
    client, completer = _client([INTERPRET_REPLY, DECOMPOSE_REPLY])
    state = _state()
    update = interpret_node(client)(state)
    state["query_type"] = update["query_type"]
    decompose_node(client)(state)
    assert {call.model for call in completer.calls} == {CHEAP[0]}


def test_malformed_interpret_reply_is_an_error_not_a_gap() -> None:
    client = StructuredClient(
        completer=ScriptedCompleter(["not json"]),
        models={Tier.CHEAP: CHEAP},
        max_attempts=1,
    )
    with pytest.raises(LLMError):
        interpret_node(client)(_state())


def test_blank_query_is_refused_before_any_model_call() -> None:
    client, completer = _client([])
    state = _state()
    state["query"] = "   "
    with pytest.raises(ValueError):
        interpret_node(client)(state)
    assert completer.calls == []


def test_sense_note_becomes_an_answer_gap() -> None:
    state = _state()
    state["query_type"] = QueryType.COMPARISON
    reply = (
        '{"questions": [{"question": "Tool X is a device", '
        '"claim_type": "definition"}],'
        ' "sense_note": "tool: read as a software library"}'
    )
    client, _ = _client([reply])
    update = decompose_node(client)(state)

    assert update["gaps"] == ["sense: tool: read as a software library"]


def test_no_sense_note_adds_no_gap() -> None:
    state = _state()
    state["query_type"] = QueryType.COMPARISON
    client, _ = _client([DECOMPOSE_REPLY])
    update = decompose_node(client)(state)

    assert update["gaps"] == []
