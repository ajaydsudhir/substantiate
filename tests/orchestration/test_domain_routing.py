from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from substantiate.domain.budget import Limits, Usage
from substantiate.domain.enums import QueryType
from substantiate.domain.investigation import Stage
from substantiate.orchestration import intake
from substantiate.sources.catalog import CATALOG
from substantiate.sources.descriptor import Access, Domain
from substantiate.verification.interpret import PROMPT, QueryInterpretation

T0 = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)
NO_CLIENT: Any = None  # the interpret call is replaced in each test


def _reply(domains: tuple[Domain, ...]) -> SimpleNamespace:
    output = QueryInterpretation(
        query_type=QueryType.VERIFICATION, domains=domains, rationale="checks a figure"
    )
    return SimpleNamespace(output=output, budget=SimpleNamespace(spent=Usage()))


def _state(trace_len: int = 0) -> Any:
    return {
        "investigation_id": uuid4(),
        "query": "what was revenue",
        "limits": Limits(
            max_tokens=10_000, max_cost_usd=Decimal("1"), max_calls=10, max_seconds=60
        ),
        "trace": [object()] * trace_len,
    }


def test_domains_default_to_none_and_reject_unknown_or_too_many() -> None:
    plain = QueryInterpretation(
        query_type=QueryType.VERIFICATION, rationale="checks a figure"
    )
    assert plain.domains == ()
    with pytest.raises(ValidationError):
        QueryInterpretation(
            query_type=QueryType.VERIFICATION,
            domains=("astrology",),  # type: ignore[arg-type]
            rationale="x",
        )
    with pytest.raises(ValidationError):
        QueryInterpretation(
            query_type=QueryType.VERIFICATION,
            domains=(Domain.FINANCE, Domain.LAW, Domain.SPORTS, Domain.NEWS),
            rationale="x",
        )


def test_prompt_lists_every_domain_name() -> None:
    for domain in Domain:
        assert domain.value in PROMPT


def test_missing_keys_add_one_not_searched_event_per_domain_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(intake, "interpret", lambda *a, **k: _reply((Domain.FINANCE,)))
    node = intake.interpret_node(client=NO_CLIENT, configured_keys=frozenset())

    update = node(_state(trace_len=2))

    assert update["domains"] == (Domain.FINANCE,)
    query_event, *skips = update["trace"]
    assert query_event.stage is Stage.INTERPRET
    assert query_event.sequence == 2
    finance = [
        source.id
        for source in CATALOG
        if source.domain is Domain.FINANCE and source.access is not Access.KEYLESS
    ]
    assert [event.decision["source"] for event in skips] == finance
    assert [event.sequence for event in skips] == list(range(3, 3 + len(finance)))
    assert skips[1].decision == {
        "source": "fred",
        "outcome": "not searched",
        "reason": "no key",
        "variable": "FRED_API_KEY",
    }
    assert all(event.cost_usd == Decimal(0) for event in skips)


def test_set_keys_add_no_skip_events(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(intake, "interpret", lambda *a, **k: _reply((Domain.FINANCE,)))
    node = intake.interpret_node(
        client=NO_CLIENT,
        configured_keys=frozenset(
            s.credential_env for s in CATALOG if s.credential_env
        ),
    )

    update = node(_state())

    assert len(update["trace"]) == 1


def test_no_domains_add_no_skip_events(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(intake, "interpret", lambda *a, **k: _reply(()))
    node = intake.interpret_node(client=NO_CLIENT, configured_keys=frozenset())

    update = node(_state())

    assert len(update["trace"]) == 1
    assert update["domains"] == ()
