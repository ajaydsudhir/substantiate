"""B4: the adaptive loop with one agent doing every search, and no separate workers.

The same graph as B5 and B6 (orchestration.graph), with one worker object standing in
for web, scholarly and multimodal. Comparing B4 with B5 isolates the value of separate
workers. This module also holds the adapter that lets any agent graph run under the
evaluation runner, so B5 and B6 reuse it.
"""

from collections.abc import Callable
from datetime import date

from substantiate.agents.interfaces import Worker
from substantiate.agents.scout import TEXT_ROUTES, Scout
from substantiate.domain.budget import Budget, BudgetExceeded, Limits
from substantiate.evaluation.dataset import Question
from substantiate.evaluation.runner import VariantAnswer
from substantiate.llm.types import LLMClient
from substantiate.orchestration.dispatch import SCOUT_NODE, VISUAL_WORKER
from substantiate.orchestration.graph import build_graph
from substantiate.orchestration.run import Runner, runner
from substantiate.orchestration.work import EvidenceLoader

ITERATION_LIMIT = 3


def remaining_limits(budget: Budget) -> Limits:
    """What is left of the run's budget. Raises BudgetExceeded when nothing is left."""
    spent, limits = budget.spent, budget.limits
    checks = (
        ("tokens", spent.tokens, limits.max_tokens),
        ("cost_usd", spent.cost_usd, limits.max_cost_usd),
        ("calls", spent.calls, limits.max_calls),
        ("seconds", spent.seconds, limits.max_seconds),
    )
    for dimension, used, limit in checks:
        if used >= limit:
            raise BudgetExceeded(dimension, used, limit)
    return Limits(
        max_tokens=limits.max_tokens - spent.tokens,
        max_cost_usd=limits.max_cost_usd - spent.cost_usd,
        max_calls=limits.max_calls - spent.calls,
        max_seconds=limits.max_seconds - spent.seconds,
    )


class AgentVariant:
    """Runs one agent per question, under the budget the evaluation runner passes in."""

    def __init__(self, name: str, run: Runner) -> None:
        self.name = name
        self._run = run

    def answer(self, question: Question, *, budget: Budget) -> VariantAnswer:
        result = self._run(question.text, remaining_limits(budget))
        # charge() enforces the run's limits and raises BudgetExceeded when crossed.
        return VariantAnswer(
            text=result.answer,
            budget=budget.charge(result.spent),
            generator=result.generator_model,
        )


def single_agent_variant(
    *,
    client: LLMClient,
    agent: Worker,
    load: EvidenceLoader,
    today: Callable[[], date],
) -> AgentVariant:
    graph = build_graph(
        client=client,
        workers={
            SCOUT_NODE: Scout({route: agent for route in TEXT_ROUTES}),
            VISUAL_WORKER: agent,
        },
        load=load,
        today=today,
        investigate_contradictions=False,
    )
    return AgentVariant("B4", runner(graph, iteration_limit=ITERATION_LIMIT))
