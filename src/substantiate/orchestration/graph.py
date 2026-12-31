"""The investigation graph: the nodes of this package, wired as ADR 0009 describes.

    interpret -> decompose -> reuse -> plan
    plan -> one worker per (open claim, worker) via Send, or straight to assess
    worker -> verify (plain edges: verify runs once after every worker of the round)
    verify -> extract -> assess   (extract judges question passages, step 251)
    assess -> refresh | investigate | plan | answer   (route_after_followups)
    refresh, investigate -> verify
    answer -> end

The graph has no model or provider code of its own. Callers pass the client, the
workers, and the loader, so tests use fakes and the API uses the real ones.
"""

import time
from collections.abc import Callable, Mapping, Sequence
from datetime import date
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from substantiate.agents.interfaces import Worker
from substantiate.agents.scout import TEXT_ROUTES, Scout
from substantiate.domain.budget import Usage
from substantiate.domain.claims import EvidenceRelationship
from substantiate.llm.types import LLMClient
from substantiate.orchestration.ablation import FULL, Ablation
from substantiate.orchestration.answer import answer_node
from substantiate.orchestration.assess import (
    ANSWER_NODE,
    AWAITING_REVIEW,
    PLAN_NODE,
    REVIEW_NODE,
    assess_node,
    route_after_assess,
)
from substantiate.orchestration.contradiction import (
    INVESTIGATE_NODE,
    investigate_node,
)
from substantiate.orchestration.dispatch import (
    ASSESS_NODE,
    SCOUT_NODE,
    VISUAL_NODE,
    VISUAL_ROUTE,
    dispatch_for,
    plan_node,
)
from substantiate.orchestration.extraction import extract_node
from substantiate.orchestration.intake import decompose_node, interpret_node
from substantiate.orchestration.refresh import (
    REFRESH_NODE,
    refresh_node,
    route_after_followups,
    stale_claims,
)
from substantiate.orchestration.review import review_node
from substantiate.orchestration.session_context import reuse_node
from substantiate.orchestration.state import InvestigationState
from substantiate.orchestration.work import (
    EvidenceLoader,
    VisualFor,
    accept_node,
    verify_node,
    worker_node,
)

VERIFY_NODE = "verify"
EXTRACT_NODE = "extract"
REUSE_NODE = "reuse"
WORKER_NAMES: tuple[str, ...] = (SCOUT_NODE, VISUAL_NODE)


def route_start(state: InvestigationState) -> str:
    """Fresh runs start with interpret. A resumed run re-enters where its decision
    left it: plan for a search request, verify for an unjudged passage, else assess."""
    resume_at = state.get("resume_at")
    if resume_at == "plan":
        return PLAN_NODE
    if resume_at == "verify":
        return VERIFY_NODE
    return ASSESS_NODE if state.get("iteration", 0) > 0 else "interpret"


def route_without_investigation(state: InvestigationState) -> str:
    """Route out of assess when the contradiction node is left out."""
    if state.get("outcome") == AWAITING_REVIEW:
        return REVIEW_NODE
    if stale_claims(state):
        return REFRESH_NODE
    return route_after_assess(state)


def _timed(node: Callable[[Any], dict[str, Any]]) -> Callable[[Any], dict[str, Any]]:
    """Count a node's wall time in the seconds budget.

    The gateway already counts the time of each model call. This adds the rest of
    the node (search, fetch, parsing), so the seconds limit covers the whole run.
    Parallel workers each count their own time, so their times add up. That is
    conservative: the limit is never looser than the wall-clock time.
    """

    def timed(payload: Any) -> dict[str, Any]:
        started = time.monotonic()
        update = node(payload)
        elapsed = time.monotonic() - started
        spent = update.get("spent", Usage())
        extra = max(0.0, elapsed - spent.seconds)
        if extra:
            update = {**update, "spent": spent + Usage(seconds=extra)}
        return update

    return timed


def _add_node(graph: Any, name: str, node: Callable[..., Any]) -> None:
    # Worker and verify nodes take a Send payload or typed state; ty rejects that
    # against a TypedDict graph (see spikes/langgraph_worker.py). Runtime is fine.
    graph.add_node(name, _timed(node))


def build_graph(
    *,
    client: LLMClient,
    workers: Mapping[str, Worker],
    configured_keys: frozenset[str] = frozenset(),
    load: EvidenceLoader,
    today: Callable[[], date],
    prior: Sequence[tuple[str, EvidenceRelationship]] = (),
    visual_for: VisualFor | None = None,
    investigate_contradictions: bool = True,
    ablation: Ablation = FULL,
    settle_prior: bool = True,
    checkpointer: BaseCheckpointSaver | None = None,
) -> CompiledStateGraph:
    """Compile the graph. `workers` needs one worker per name in WORKER_NAMES.

    `investigate_contradictions=False` leaves out the investigate node (B5 in the
    evaluation); contradicted claims then go straight to the answer. `ablation`
    removes one part of the system (orchestration.ablation); FULL removes nothing.
    `settle_prior=False` keeps earlier verdicts as evidence without settling the
    claims, so every claim is searched again (see session_context.reuse_node).
    """
    missing = [name for name in WORKER_NAMES if name not in workers]
    if missing:
        raise ValueError(f"no worker for: {', '.join(missing)}")
    scout = workers[SCOUT_NODE]
    if not isinstance(scout, Scout):
        raise TypeError(f"the {SCOUT_NODE} node needs a Scout")
    routes = tuple(r for r in TEXT_ROUTES if r in ablation.workers)
    enabled = [SCOUT_NODE] if routes else []
    if VISUAL_ROUTE in ablation.workers:
        enabled.append(VISUAL_NODE)
    # Ablation removes routes, not the node: the Scout runs with the routes left on.
    runners: dict[str, Worker] = {VISUAL_NODE: workers[VISUAL_NODE]}
    if routes:
        runners[SCOUT_NODE] = scout.only(routes)
    web_on = "web" in ablation.workers
    loop_on = ablation.sufficiency
    # Refresh and investigation search the web, and only run inside the loop.
    refresh_on = web_on and loop_on
    investigate_on = (
        investigate_contradictions and ablation.contradiction and refresh_on
    )

    graph = StateGraph(InvestigationState)  # ty: ignore[invalid-argument-type]
    _add_node(graph, "interpret", interpret_node(client, configured_keys))
    _add_node(graph, "decompose", decompose_node(client))
    _add_node(graph, REUSE_NODE, reuse_node(prior, load, settle=settle_prior))
    _add_node(graph, PLAN_NODE, plan_node)
    for name in enabled:
        _add_node(
            graph,
            name,
            worker_node(
                runners[name],
                visual_for=visual_for if name == VISUAL_NODE else None,
            ),
        )
    verify = verify_node(client, load) if ablation.verifier else accept_node(load)
    _add_node(graph, VERIFY_NODE, verify)
    _add_node(graph, EXTRACT_NODE, extract_node(client, load, judge=ablation.verifier))
    _add_node(graph, ASSESS_NODE, assess_node(client, today=today))
    if investigate_on:
        _add_node(graph, INVESTIGATE_NODE, investigate_node(scout.only(["web"])))
    if refresh_on:
        _add_node(graph, REFRESH_NODE, refresh_node(scout.only(["web"])))
    _add_node(graph, ANSWER_NODE, answer_node(today=today, client=client, load=load))
    _add_node(graph, REVIEW_NODE, review_node())

    # A run with rounds already done is a resumed one: it goes back to assess.
    graph.add_conditional_edges(
        START, route_start, ["interpret", PLAN_NODE, VERIFY_NODE, ASSESS_NODE]
    )
    graph.add_edge("interpret", "decompose")
    graph.add_edge("decompose", REUSE_NODE)
    graph.add_edge(REUSE_NODE, PLAN_NODE)
    graph.add_conditional_edges(
        PLAN_NODE,
        dispatch_for(frozenset(enabled), weights={SCOUT_NODE: len(routes)}),
        [*enabled, ASSESS_NODE],
    )
    for name in enabled:
        graph.add_edge(name, VERIFY_NODE)
    graph.add_edge(VERIFY_NODE, EXTRACT_NODE)
    graph.add_edge(EXTRACT_NODE, ASSESS_NODE)
    if not loop_on:
        graph.add_edge(ASSESS_NODE, ANSWER_NODE)
    elif investigate_on:
        graph.add_conditional_edges(
            ASSESS_NODE,
            route_after_followups,
            [REFRESH_NODE, INVESTIGATE_NODE, PLAN_NODE, ANSWER_NODE, REVIEW_NODE],
        )
        graph.add_edge(INVESTIGATE_NODE, VERIFY_NODE)
    elif refresh_on:
        graph.add_conditional_edges(
            ASSESS_NODE,
            route_without_investigation,
            [REFRESH_NODE, PLAN_NODE, ANSWER_NODE, REVIEW_NODE],
        )
    else:
        graph.add_conditional_edges(
            ASSESS_NODE, route_after_assess, [PLAN_NODE, ANSWER_NODE, REVIEW_NODE]
        )
    if refresh_on:
        graph.add_edge(REFRESH_NODE, VERIFY_NODE)
    graph.add_edge(ANSWER_NODE, END)
    graph.add_edge(REVIEW_NODE, END)
    return graph.compile(checkpointer=checkpointer)
