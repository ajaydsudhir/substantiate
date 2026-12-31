"""Worker process for the kill test (task 7.7). Runs queued jobs until none is left.

Usage: kill_child.py DATABASE_URL PAID_LOG

Every node makes one fake paid call through the durable completer, so the kill
test can compare paid calls (PAID_LOG lines) with recorded calls (call_cache rows).
"""

import operator
import sys
import time
from decimal import Decimal
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from substantiate.domain.budget import Usage
from substantiate.domain.enums import AnswerStatus
from substantiate.llm.durable import DurableCompleter
from substantiate.llm.types import RawCompletion
from substantiate.orchestration.checkpoint import PostgresCheckpointSaver
from substantiate.orchestration.run import InvestigationResult, _final_state
from substantiate.settings import Settings
from substantiate.storage import jobs
from substantiate.storage.call_cache import CallCache
from substantiate.storage.engine import make_engine
from substantiate.storage.orm import JobRow
from substantiate.worker import process_next

NODES = ["n1", "n2", "n3", "n4", "n5"]
LEASE = 2
PAID_COST = Decimal("0.01")


class Trail(TypedDict, total=False):
    trail: Annotated[list[str], operator.add]
    spent: Annotated[list[Usage], operator.add]


class Reply(BaseModel):
    text: str


class PaidProvider:
    """Stands in for a paid model. Logs each call before it returns, as a paid call
    is made before its reply can be recorded."""

    def __init__(self, log_path: str) -> None:
        self._log_path = log_path

    def complete(self, *, model, prompt, schema, max_output_tokens, images=()):  # type: ignore[no-untyped-def]
        with open(self._log_path, "a", encoding="utf-8") as log:
            log.write(f"{prompt}\n")
            log.flush()
        return RawCompletion(text="{}", usage=Usage(cost_usd=PAID_COST, calls=1))


def main() -> int:
    url, paid_log = sys.argv[1], sys.argv[2]
    engine = make_engine(url)
    settings = Settings(
        _env_file=None,
        database_url=url,
        run_mode="queue",
        worker_lease_seconds=LEASE,
        worker_heartbeat_seconds=1,
        worker_poll_seconds=0.05,
    )

    def run(investigation_id, session_id, query, on_stage, source="all", **_options):  # type: ignore[no-untyped-def]
        completer = DurableCompleter(
            inner=PaidProvider(paid_log), store=CallCache(engine, investigation_id)
        )

        def node(name: str):  # type: ignore[no-untyped-def]
            def step(state: Trail) -> dict[str, Any]:
                reply = completer.complete(
                    model="fake",
                    prompt=f"{investigation_id}:{name}",
                    schema=Reply,
                    max_output_tokens=8,
                )
                return {"trail": [name], "spent": [reply.usage]}

            return step

        builder = StateGraph(Trail)  # ty: ignore[invalid-argument-type]
        for name in NODES:
            builder.add_node(name, node(name))
        builder.add_edge(START, NODES[0])
        for a, b in zip(NODES, NODES[1:], strict=False):
            builder.add_edge(a, b)
        builder.add_edge(NODES[-1], END)
        graph = builder.compile(checkpointer=PostgresCheckpointSaver(engine))
        start: Any = {"trail": [], "spent": []}
        final, _ = _final_state(graph, start, 50, None, str(investigation_id))
        spent = sum((usage.cost_usd for usage in final["spent"]), Decimal(0))
        return InvestigationResult(
            answer=",".join(final["trail"]),
            answer_status=AnswerStatus.LIMITED,
            claims=(),
            gaps=(),
            trace=(),
            spent=Usage(cost_usd=spent, calls=len(final["spent"])),
        )

    while True:
        if process_next(engine, run, settings, f"kill-{time.time_ns()}"):
            continue
        with Session(engine) as db:
            open_jobs = db.scalar(
                select(func.count())
                .select_from(JobRow)
                .where(JobRow.state.in_([jobs.QUEUED, jobs.RUNNING]))
            )
        if not open_jobs:
            return 0
        time.sleep(0.05)


if __name__ == "__main__":
    sys.exit(main())
