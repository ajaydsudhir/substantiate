"""B6: B5 plus the contradiction investigation node (orchestration.contradiction).

A claim that an independent source contradicts gets one more targeted search before
the answer. Comparing B6 with B5 isolates the value of that node.
"""

from collections.abc import Callable, Mapping
from datetime import date

from substantiate.agents.interfaces import Worker
from substantiate.evaluation.agent_b4 import ITERATION_LIMIT, AgentVariant
from substantiate.llm.types import LLMClient
from substantiate.orchestration.graph import build_graph
from substantiate.orchestration.run import runner
from substantiate.orchestration.work import EvidenceLoader, VisualFor


def contradiction_variant(
    *,
    client: LLMClient,
    workers: Mapping[str, Worker],
    load: EvidenceLoader,
    today: Callable[[], date],
    visual_for: VisualFor | None = None,
) -> AgentVariant:
    graph = build_graph(
        client=client,
        workers=workers,
        load=load,
        today=today,
        visual_for=visual_for,
        investigate_contradictions=True,
    )
    return AgentVariant("B6", runner(graph, iteration_limit=ITERATION_LIMIT))
