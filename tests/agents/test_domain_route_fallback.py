"""Model fallback in the domain route (task 8.4): used only when no curated series
matches the query, and its spend reaches the worker's budget."""

import json
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid4, uuid5

import httpx
from pydantic import BaseModel

from substantiate.agents.domain_route import DomainRoute
from substantiate.agents.interfaces import Bounds, WorkerTask
from substantiate.agents.search_ingest import IngestOutcome
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.llm.types import LLMResult, Tier
from substantiate.retrieval.providers.base import IntervalLimiter
from substantiate.retrieval.providers.worldbank import WorldBankProvider
from substantiate.sources.descriptor import Domain

FIXTURE = Path(__file__).parent.parent / "retrieval" / "fixtures" / "stats"
LLM_COST = Decimal("0.002")
INGEST_COST = Decimal("0.001")


def _budget() -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=100_000,
            max_cost_usd=Decimal("10"),
            max_calls=100,
            max_seconds=1000.0,
        )
    )


class FakeModel:
    def __init__(self, code: str) -> None:
        self.code = code
        self.calls = 0

    def generate[T: BaseModel](
        self,
        *,
        prompt: str,
        schema: type[T],
        tier: Tier,
        budget: Budget,
        images: Sequence[bytes] = (),
        allowed_providers: frozenset[str] | None = None,
    ) -> LLMResult[T]:
        self.calls += 1
        usage = Usage(calls=1, cost_usd=LLM_COST)
        return LLMResult(
            output=schema.model_validate({"code": self.code}),
            model="fake",
            usage=usage,
            budget=budget.reserve(usage),
        )


class Ingest:
    def __init__(self) -> None:
        self.urls: list[str] = []

    def __call__(self, result: Any, url: str, budget: Budget) -> IngestOutcome:
        self.urls.append(url)
        cost = Usage(calls=1, cost_usd=INGEST_COST)
        return IngestOutcome(
            evidence_ids=(uuid5(NAMESPACE_URL, url),), budget=budget.reserve(cost)
        )


def _world_bank() -> WorldBankProvider:
    body = json.loads((FIXTURE / "worldbank_gdp_de.json").read_text())
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body))
    )
    return WorldBankProvider(
        client, limiter=IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)
    )


def _task(query: str) -> WorkerTask:
    return WorkerTask(
        investigation_id=uuid4(),
        claim_id=None,
        query=query,
        domains=(Domain.GOVERNMENT,),
    )


def _route(model: FakeModel, ingest: Ingest) -> DomainRoute:
    return DomainRoute(
        [(Domain.GOVERNMENT, _world_bank())],
        ingest=ingest,
        bounds=Bounds(max_steps=50, max_calls=50),
        client=model,
    )


def test_a_topic_match_makes_no_model_call() -> None:
    model, ingest = FakeModel("NONE"), Ingest()

    _route(model, ingest).run(_task("GDP growth in Germany"), budget=_budget())

    assert model.calls == 0
    assert ingest.urls, "the matched series should be ingested"


def test_no_topic_match_lets_the_model_pick_and_keeps_its_spend() -> None:
    model, ingest = FakeModel("NY.GDP.MKTP.KD.ZG"), Ingest()

    run = _route(model, ingest).run(
        _task("how did Germany's output change"), budget=_budget()
    )

    assert model.calls == 1
    assert ingest.urls, "the chosen series should be ingested"
    assert run.budget.spent.cost_usd == LLM_COST + INGEST_COST


def test_a_code_outside_the_list_searches_nothing_but_keeps_the_spend() -> None:
    model, ingest = FakeModel("MADE.UP.CODE"), Ingest()

    run = _route(model, ingest).run(
        _task("how did Germany's output change"), budget=_budget()
    )

    assert model.calls == 1
    assert ingest.urls == []
    assert run.budget.spent.cost_usd == LLM_COST


def test_a_question_that_names_no_country_makes_no_model_call() -> None:
    model, ingest = FakeModel("NY.GDP.MKTP.KD.ZG"), Ingest()

    _route(model, ingest).run(_task("how did output change"), budget=_budget())

    assert model.calls == 0
    assert ingest.urls == []
