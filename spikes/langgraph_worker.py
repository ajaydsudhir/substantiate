"""Fake orchestrator with two fake workers in parallel, a loop and a stop condition.

Run it with `uv run python spikes/langgraph_worker.py`. It calls no model and
no network. Each round the orchestrator fans out to two workers at once, the
workers join at an assess node, and assess either loops back or stops. The
script checks that the graph terminates on both stop paths. Pytest does not
run spikes.
"""

import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

RECURSION_LIMIT = 25  # LangGraph's own step cap, a second safety net


class State(TypedDict):
    findings: Annotated[list[str], operator.add]
    rounds: int
    stop_reason: str


def build(enough_findings: int, max_rounds: int):
    def orchestrator(state: State) -> dict:
        return {}  # fan-out point; a real one would plan the round here

    def worker_a(state: State) -> dict:
        return {"findings": [f"a{state['rounds']}"]}

    def worker_b(state: State) -> dict:
        return {"findings": [f"b{state['rounds']}"]}

    def assess(state: State) -> dict:
        rounds = state["rounds"] + 1
        if len(state["findings"]) >= enough_findings:
            return {"rounds": rounds, "stop_reason": "enough findings"}
        if rounds >= max_rounds:
            return {"rounds": rounds, "stop_reason": "round limit"}
        return {"rounds": rounds}

    def route(state: State) -> str:
        return END if state["stop_reason"] else "orchestrator"

    # ty 1.x rejects a plain TypedDict state for StateGraph (false positive,
    # also with no Annotated fields). Evidence for the type checker ADR (step 40).
    graph = StateGraph(State)  # ty: ignore[invalid-argument-type]
    graph.add_node("orchestrator", orchestrator)
    graph.add_node("worker_a", worker_a)
    graph.add_node("worker_b", worker_b)
    graph.add_node("assess", assess)
    graph.add_edge(START, "orchestrator")
    graph.add_edge("orchestrator", "worker_a")
    graph.add_edge("orchestrator", "worker_b")
    graph.add_edge(["worker_a", "worker_b"], "assess")  # join: wait for both
    graph.add_conditional_edges("assess", route)
    return graph.compile()


def run(enough_findings: int, max_rounds: int) -> State:
    start: State = {"findings": [], "rounds": 0, "stop_reason": ""}
    return build(enough_findings, max_rounds).invoke(
        start, {"recursion_limit": RECURSION_LIMIT}
    )


def main() -> None:
    result = run(enough_findings=4, max_rounds=3)
    print(f"findings: {result['findings']}")
    print(f"rounds: {result['rounds']}, stop reason: {result['stop_reason']}")
    assert result["stop_reason"] == "enough findings", result
    assert result["rounds"] == 2 and len(result["findings"]) == 4, result

    result = run(enough_findings=100, max_rounds=3)
    reason = result["stop_reason"]
    print(f"round-limit run: rounds {result['rounds']}, stop reason: {reason}")
    assert result["stop_reason"] == "round limit" and result["rounds"] == 3, result
    print("graph terminated on both stop paths")


if __name__ == "__main__":
    main()
