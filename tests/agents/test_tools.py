import pytest

from substantiate.agents.interfaces import Bounds
from substantiate.agents.tools import (
    CallLimitExceeded,
    StepLimitExceeded,
    Tool,
    ToolNotAllowed,
    ToolRegistry,
)


def _echo(value: str) -> str:
    return value


def _registry(*, max_steps: int, max_calls: int) -> ToolRegistry:
    return ToolRegistry(
        {
            "search": Tool(_echo, costly=True),
            "local": Tool(_echo, costly=False),
        },
        allowed=("search", "local"),
        bounds=Bounds(max_steps=max_steps, max_calls=max_calls),
    )


def test_allowed_tool_runs_and_is_counted() -> None:
    registry = _registry(max_steps=5, max_calls=5)
    assert registry.call("search", "q") == "q"
    assert (registry.steps, registry.calls) == (1, 1)


def test_tool_outside_allow_list_is_refused_even_if_registered() -> None:
    registry = ToolRegistry(
        {"search": Tool(_echo, costly=True), "admin": Tool(_echo)},
        allowed=("search",),
        bounds=Bounds(max_steps=5, max_calls=5),
    )
    with pytest.raises(ToolNotAllowed):
        registry.call("admin", "x")
    assert registry.steps == 0


def test_allow_list_naming_an_unregistered_tool_is_a_config_error() -> None:
    with pytest.raises(ValueError, match="not registered"):
        ToolRegistry(
            {"search": Tool(_echo)},
            allowed=("search", "fetch"),
            bounds=Bounds(max_steps=5, max_calls=5),
        )


def test_step_limit_stops_before_the_next_call() -> None:
    registry = _registry(max_steps=2, max_calls=10)
    registry.call("local", "a")
    registry.call("local", "b")
    with pytest.raises(StepLimitExceeded):
        registry.call("local", "c")
    assert registry.steps == 2


def test_call_limit_counts_only_costly_tools() -> None:
    registry = _registry(max_steps=10, max_calls=1)
    registry.call("local", "a")
    registry.call("local", "b")  # free tool: no call counted
    registry.call("search", "c")
    with pytest.raises(CallLimitExceeded):
        registry.call("search", "d")
    assert (registry.steps, registry.calls) == (3, 1)
