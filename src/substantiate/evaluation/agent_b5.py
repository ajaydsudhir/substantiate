"""B5: the full orchestrator with separate workers, without contradiction investigation.

Separate web, scholarly and multimodal workers, planned and verified by the graph,
with the assess-driven refresh loop. The contradiction node is left out here; B6
adds it, so B5 and B6 differ only by that node.
"""

from collections.abc import Callable, Mapping
from datetime import date

from substantiate.agents.interfaces import Worker
from substantiate.evaluation.agent_b4 import ITERATION_LIMIT, AgentVariant
from substantiate.llm.types import LLMClient
from substantiate.orchestration.graph import build_graph
from substantiate.orchestration.run import runner
from substantiate.orchestration.work import EvidenceLoader, VisualFor


def orchestrator_variant(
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
        investigate_contradictions=False,
    )
    return AgentVariant("B5", runner(graph, iteration_limit=ITERATION_LIMIT))
