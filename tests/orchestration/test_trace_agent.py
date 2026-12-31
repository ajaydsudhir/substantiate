"""Every trace event names the agent that made its decision (task 11.1)."""

import ast
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from substantiate.domain.investigation import AgentName, Stage
from substantiate.orchestration.intake import trace_event
from substantiate.orchestration.state import InvestigationState

ORCHESTRATION = Path(__file__).parents[2] / "src" / "substantiate" / "orchestration"


def test_trace_event_carries_the_agent_it_was_given() -> None:
    state: InvestigationState = {"investigation_id": uuid4(), "trace": []}

    event = trace_event(
        state,
        Stage.VERIFY,
        {"verified": 1},
        Decimal("0.02"),
        agent=AgentName.VERIFIER,
    )

    assert event.agent is AgentName.VERIFIER
    assert event.cost_usd == Decimal("0.02")


def _agent_keyword(call: ast.Call) -> ast.expr | None:
    for keyword in call.keywords:
        if keyword.arg == "agent":
            return keyword.value
    return None


def _calls_named(tree: ast.AST, name: str) -> list[ast.Call]:
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and (
            (isinstance(node.func, ast.Name) and node.func.id == name)
            or (isinstance(node.func, ast.Attribute) and node.func.attr == name)
        )
    ]


def test_every_trace_event_site_names_an_agent() -> None:
    """A new trace event without an agent fails here, so the trace can always say who
    decided. The helper and the direct TraceEvent construction are both checked."""
    sites: list[str] = []
    for path in sorted(ORCHESTRATION.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        helper = {
            id(node)
            for fn in ast.walk(tree)
            if isinstance(fn, ast.FunctionDef) and fn.name == "trace_event"
            for node in ast.walk(fn)
        }
        for call in _calls_named(tree, "trace_event") + _calls_named(
            tree, "TraceEvent"
        ):
            if id(call) in helper:
                continue  # the helper forwards its own agent parameter
            value = _agent_keyword(call)
            sites.append(f"{path.name}:{call.lineno}")
            assert value is not None, f"{path.name}:{call.lineno} has no agent="
            assert (
                isinstance(value, ast.Attribute)
                and isinstance(value.value, ast.Name)
                and value.value.id == "AgentName"
            ), f"{path.name}:{call.lineno} agent must be an AgentName member"
    assert len(sites) >= 16  # the sites that existed when 11.1 was written
