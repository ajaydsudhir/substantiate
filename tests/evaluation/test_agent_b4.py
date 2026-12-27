from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from substantiate.agents.interfaces import WorkerRun, WorkerTask
from substantiate.domain.budget import Budget, BudgetExceeded, Limits, Usage
from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.domain.investigation import EvidenceBundle
from substantiate.evaluation.agent_b4 import (
    AgentVariant,
    remaining_limits,
    single_agent_variant,
)
from substantiate.evaluation.dataset import Question
from substantiate.evaluation.judge import AnswerJudge, pinned_judge_client
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier
from substantiate.orchestration.state import SourceFacts

TODAY = date(2026, 12, 1)
CHEAP = ("openai/gpt-6-luna",)
STRONG = ("openai/strong-model",)
QUESTION = Question(id="q1", dataset="fixture", text="does tool X support JSON output")
INTERPRET = '{"query_type": "verification", "rationale": "checks a capability"}'
DECOMPOSE = (
    '{"questions": [{"question": "Tool X supports JSON output.", '
    '"claim_type": "capability"}]}'
)
CANDIDATE = '{"candidates": [{"text": "Drafted answer.", "passage_labels": ["P1"]}]}'
SUPPORTS = '{"relationship_type": "supports", "explanation": "quoted part"}'
ADVISORY_YES = '{"answers_query": true, "reason": "the claim answers the query"}'
DRAFT = '{"sentences": [{"text": "Drafted answer.", "claim_labels": ["C1"]}]}'
LIMITS = Limits(
    max_tokens=1_000_000,
    max_cost_usd=Decimal("10"),
    max_calls=500,
    max_seconds=1000.0,
)


def _item(passage: str, origin: str) -> tuple[Evidence, SourceFacts]:
    item = Evidence(
        id=uuid4(),
        source_id=uuid4(),
        content=passage,
        modality=Modality.TEXT,
        extraction_method="fixture",
        content_hash=content_hash(passage),
    )
    facts = SourceFacts(
        origin=origin,
        source_type=SourceType.PEER_REVIEWED_PAPER,
        modality=Modality.TEXT,
        published_on=date(2026, 6, 1),
    )
    return item, facts


class FixtureAgent:
    """One agent that finds the same fixture passages for any search."""

    name = "agent"

    def __init__(self, evidence_ids: tuple) -> None:
        self._ids = evidence_ids

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        budget = budget.charge(Usage(calls=1, cost_usd=Decimal("0.01")))
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=self.name,
            evidence_ids=self._ids,
            rationale="search",
        )
        return WorkerRun(bundle=bundle, budget=budget)


def _fixture() -> tuple[AgentVariant, ScriptedCompleter, Budget]:
    first, first_facts = _item("Tool X returns JSON.", "doi:10.1000/paper")
    second, second_facts = _item("Tool X manual lists JSON.", "doi:10.1000/docs")
    table = {first.id: (first, first_facts), second.id: (second, second_facts)}
    completer = ScriptedCompleter(
        [
            INTERPRET,
            DECOMPOSE,
            CANDIDATE,
            SUPPORTS,
            SUPPORTS,
            ADVISORY_YES,
            DRAFT,
        ]
    )
    client = StructuredClient(
        completer=completer,
        models={Tier.CHEAP: CHEAP, Tier.STRONG: STRONG},
        max_attempts=1,
    )
    variant = single_agent_variant(
        client=client,
        agent=FixtureAgent((first.id, second.id)),
        load=lambda ids: {eid: table[eid] for eid in ids if eid in table},
        today=lambda: TODAY,
    )
    return variant, completer, Budget(limits=LIMITS)


def test_b4_answers_the_fixture_question_and_charges_the_run() -> None:
    variant, completer, budget = _fixture()

    result = variant.answer(QUESTION, budget=budget)

    assert variant.name == "B4"
    assert result.text.startswith("Verified:")
    assert result.budget.spent.calls > 0
    assert result.budget.spent.cost_usd > 0
    assert len(completer.calls) == 7  # every scripted reply was used


def test_b4_stops_with_budget_exceeded_when_nothing_is_left() -> None:
    variant, _, budget = _fixture()
    spent = budget.charge(Usage(calls=500))  # the call limit is used up

    with pytest.raises(BudgetExceeded):
        variant.answer(QUESTION, budget=spent)


def test_remaining_limits_subtracts_what_was_spent() -> None:
    budget = Budget(limits=LIMITS).charge(Usage(calls=2, cost_usd=Decimal("1")))

    left = remaining_limits(budget)

    assert left.max_calls == LIMITS.max_calls - 2
    assert left.max_cost_usd == Decimal("9")


def test_b4_answer_names_the_model_that_wrote_its_claims() -> None:
    # The answer text is composed from claims that the decompose model wrote, so the
    # judge's provider check must see that model, not None.
    variant, _, budget = _fixture()

    assert variant.answer(QUESTION, budget=budget).generator == CHEAP[0]


def test_judge_refuses_a_b4_answer_from_the_judges_provider_before_any_call() -> None:
    # CHEAP is openai, the same provider as the judge model: refused, nothing sent.
    variant, _, budget = _fixture()
    answer = variant.answer(QUESTION, budget=budget)
    judge_completer = ScriptedCompleter([])
    judge = AnswerJudge(client=pinned_judge_client(judge_completer))

    with pytest.raises(ValueError, match="generator's provider"):
        judge.grade(
            question=QUESTION.text,
            gold_answer="yes",
            answer=answer.text,
            generator_model=answer.generator,
            budget=budget,
        )
    assert judge_completer.calls == []
