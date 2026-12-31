import operator
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any, TypedDict
from uuid import UUID, uuid4

import pytest
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session

from substantiate.domain.budget import Usage
from substantiate.domain.investigation import Investigation
from substantiate.orchestration.checkpoint import PostgresCheckpointSaver
from substantiate.storage.orm import CheckpointRow, InvestigationRow
from substantiate.storage.session_repository import SessionRepository

T0 = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)
NODES = ["n1", "n2", "n3", "n4", "n5"]


class Trail(TypedDict, total=False):
    trail: Annotated[list[str], operator.add]
    spent: Annotated[list[Usage], operator.add]


def _investigation(engine: Engine) -> UUID:
    with Session(engine) as db:
        repo = SessionRepository(db)
        session_id = uuid4()
        repo.open_session(session_id, T0)
        investigation_id = uuid4()
        repo.add_investigation(
            Investigation(
                id=investigation_id,
                session_id=session_id,
                query="q",
                created_at=T0,
            )
        )
        db.commit()
    return investigation_id


@pytest.fixture
def graph_factory(migrated_engine: Engine) -> Iterator[Any]:
    """Build the five-node graph with the Postgres saver. Node n4 raises once, as a
    worker would when it is killed mid-run. Calls are recorded in order."""
    calls: list[str] = []
    crash = {"armed": True}

    def node(name: str):  # type: ignore[no-untyped-def]
        def run(state: Trail) -> dict[str, Any]:
            calls.append(name)
            if name == "n4" and crash["armed"]:
                crash["armed"] = False
                raise RuntimeError("worker killed")
            return {
                "trail": [name],
                "spent": [Usage(cost_usd=Decimal("0.01"), calls=1)],
            }

        return run

    def build() -> Any:
        builder = StateGraph(Trail)  # ty: ignore[invalid-argument-type]
        for name in NODES:
            builder.add_node(name, node(name))
        builder.add_edge(START, "n1")
        for a, b in zip(NODES, NODES[1:], strict=False):
            builder.add_edge(a, b)
        builder.add_edge("n5", END)
        return builder.compile(checkpointer=PostgresCheckpointSaver(migrated_engine))

    yield build, calls


def test_resume_continues_after_last_finished_node_without_repeat_spend(
    migrated_engine: Engine, graph_factory: Any
) -> None:
    build, calls = graph_factory
    investigation_id = _investigation(migrated_engine)
    config = {"configurable": {"thread_id": str(investigation_id)}}

    with pytest.raises(RuntimeError):
        build().invoke({"trail": [], "spent": []}, config)
    assert calls == ["n1", "n2", "n3", "n4"]

    calls.clear()
    # None input: continue the thread from its latest checkpoint.
    final = build().invoke(None, config)

    assert calls == ["n4", "n5"]  # n1 to n3 are not run again
    assert final["trail"] == NODES
    total = sum((usage.cost_usd for usage in final["spent"]), Decimal(0))
    assert total == Decimal("0.05")  # five paid nodes, each counted once


def test_purging_an_investigation_deletes_its_checkpoints(
    migrated_engine: Engine, graph_factory: Any
) -> None:
    build, _ = graph_factory
    investigation_id = _investigation(migrated_engine)
    config = {"configurable": {"thread_id": str(investigation_id)}}
    # The run stops at n4, which leaves checkpoints for n1 to n3 behind.
    with pytest.raises(RuntimeError):
        build().invoke({"trail": [], "spent": []}, config)

    with Session(migrated_engine) as db:
        before = db.scalar(select(func.count()).select_from(CheckpointRow))
        db.execute(
            delete(InvestigationRow).where(InvestigationRow.id == investigation_id)
        )
        db.commit()
        after = db.scalar(select(func.count()).select_from(CheckpointRow))
    assert before is not None and before > 0
    assert after == 0


def test_unknown_thread_has_no_checkpoint(migrated_engine: Engine) -> None:
    saver = PostgresCheckpointSaver(migrated_engine)
    assert saver.get_tuple({"configurable": {"thread_id": str(uuid4())}}) is None


def test_run_path_resumes_from_checkpoint_when_thread_id_given(
    migrated_engine: Engine, graph_factory: Any
) -> None:
    """The run path (`_final_state`) continues a thread that has a checkpoint instead
    of starting it again."""
    from substantiate.orchestration.run import _final_state

    build, calls = graph_factory
    investigation_id = _investigation(migrated_engine)
    start: Any = {"trail": [], "spent": []}

    with pytest.raises(RuntimeError):
        _final_state(build(), start, 50, None, str(investigation_id))
    assert calls == ["n1", "n2", "n3", "n4"]

    calls.clear()
    final, _ = _final_state(build(), start, 50, None, str(investigation_id))
    assert calls == ["n4", "n5"]
    assert final["trail"] == NODES


def test_paid_call_made_before_a_crash_is_billed_once(
    migrated_engine: Engine,
) -> None:
    """A node pays for a model call, then the worker dies before the node returns.
    The re-run gets the reply from the call cache: the provider is billed once, and
    the run's spend counts that call once."""
    from pydantic import BaseModel

    from substantiate.llm.durable import DurableCompleter
    from substantiate.llm.types import RawCompletion

    class Ping(BaseModel):
        ok: bool

    class Provider:
        def __init__(self) -> None:
            self.billed = 0

        def complete(self, **_: Any) -> RawCompletion:
            self.billed += 1
            return RawCompletion(
                text='{"ok": true}',
                usage=Usage(cost_usd=Decimal("0.02"), calls=1),
            )

    class Cache:
        """Adapter from CallCache (investigation-scoped) to the CallStore protocol."""

        def __init__(self, store: CallCache) -> None:
            self._store = store

        def get(self, key: str) -> dict[str, Any] | None:
            return self._store.get(key)

        def put(self, key: str, payload: dict[str, Any]) -> None:
            self._store.put(key, payload)

    from substantiate.storage.call_cache import CallCache

    investigation_id = _investigation(migrated_engine)
    provider = Provider()
    armed = {"on": True}
    completer = DurableCompleter(
        inner=provider, store=Cache(CallCache(migrated_engine, investigation_id))
    )

    def plain(state: Trail) -> dict[str, Any]:
        return {"trail": ["n1"], "spent": [Usage(cost_usd=Decimal("0.01"))]}

    def paid(state: Trail) -> dict[str, Any]:
        raw = completer.complete(
            model="m", prompt="p", schema=Ping, max_output_tokens=10
        )
        if armed["on"]:
            armed["on"] = False
            raise RuntimeError("worker killed after the paid call")
        return {"trail": ["n2"], "spent": [raw.usage]}

    builder = StateGraph(Trail)  # ty: ignore[invalid-argument-type]
    builder.add_node("n1", plain)
    builder.add_node("n2", paid)
    builder.add_edge(START, "n1")
    builder.add_edge("n1", "n2")
    builder.add_edge("n2", END)
    graph = builder.compile(checkpointer=PostgresCheckpointSaver(migrated_engine))
    config: RunnableConfig = {"configurable": {"thread_id": str(investigation_id)}}

    with pytest.raises(RuntimeError):
        graph.invoke({"trail": [], "spent": []}, config)
    final = graph.invoke(None, config)

    assert provider.billed == 1  # the provider charged once, not twice
    total = sum((usage.cost_usd for usage in final["spent"]), Decimal(0))
    assert total == Decimal("0.03")  # n1 0.01 + the paid call 0.02, each once


def test_cancel_stops_after_finished_node_and_keeps_its_spend(
    migrated_engine: Engine, graph_factory: Any
) -> None:
    """A stop request is read after each finished node: n3 never starts, and the
    spend of n1 and n2 is returned with the state."""
    from substantiate.orchestration.run import _final_state

    build, calls = graph_factory
    investigation_id = _investigation(migrated_engine)

    start: Any = {"trail": [], "spent": []}
    state, stopped = _final_state(
        build(),
        start,
        50,
        None,
        str(investigation_id),
        lambda: len(calls) >= 2,
    )

    assert stopped is True
    assert calls == ["n1", "n2"]
    assert state["trail"] == ["n1", "n2"]
    total = sum((usage.cost_usd for usage in state["spent"]), Decimal(0))
    assert total == Decimal("0.02")
