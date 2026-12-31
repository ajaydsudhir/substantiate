"""Diagram nodes and edges from the Reader vision tool (task 9.3). Fake client only."""

import json
from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from substantiate.agents.interfaces import Bounds, VisualCandidate, WorkerTask
from substantiate.agents.reader import VisualReader
from substantiate.domain.budget import Budget, Limits
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier

VISION = ("gemini/gemini-2.5-flash-lite",)
QUERY = "which services read the database"
BOX = [0.05, 0.1, 0.95, 0.9]


def _budget() -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=100_000,
            max_cost_usd=Decimal("10"),
            max_calls=100,
            max_seconds=1000.0,
        )
    )


def _id(label: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"test-diagram/{label}")


def _worker(replies: list[str]) -> VisualReader:
    client = StructuredClient(
        completer=ScriptedCompleter(replies),
        models={Tier.VISION: VISION},
        max_attempts=1,
    )
    return VisualReader(client, bounds=Bounds(max_steps=50, max_calls=10))


def _task() -> WorkerTask:
    return WorkerTask(
        investigation_id=uuid4(),
        claim_id=None,
        query=QUERY,
        visual_candidates=(VisualCandidate(evidence_id=_id("fig"), image=b"png"),),
    )


def _diagram(**overrides: object) -> str:
    fields: dict[str, object] = {
        "relevant": True,
        "reading": "Architecture diagram of the reporting stack",
        "bbox": BOX,
        "nodes": [{"label": "API"}, {"label": "Worker"}, {"label": "Database"}],
        "edges": [
            {"source": "API", "target": "Database", "label": "writes"},
            {"source": "Worker", "target": "Database", "label": "reads"},
        ],
    }
    fields.update(overrides)
    return json.dumps(fields)


def test_each_node_and_edge_is_a_finding_with_the_figure_box() -> None:
    run = _worker([_diagram()]).run(_task(), budget=_budget())

    assert [f.reading for f in run.findings] == [
        "Architecture diagram of the reporting stack",
        "Diagram node: API",
        "Diagram node: Worker",
        "Diagram node: Database",
        "Diagram edge: API -> Database (writes)",
        "Diagram edge: Worker -> Database (reads)",
    ]
    assert {f.bbox for f in run.findings} == {(0.05, 0.1, 0.95, 0.9)}
    assert {f.evidence_id for f in run.findings} == {_id("fig")}


def test_an_edge_without_a_label_has_no_parenthesis() -> None:
    reply = _diagram(
        nodes=[{"label": "A"}, {"label": "B"}],
        edges=[{"source": "A", "target": "B"}],
    )
    run = _worker([reply]).run(_task(), budget=_budget())

    assert run.findings[-1].reading == "Diagram edge: A -> B"


def test_an_edge_to_an_unnamed_node_makes_the_image_a_gap() -> None:
    reply = _diagram(edges=[{"source": "API", "target": "Cache", "label": ""}])
    run = _worker([reply]).run(_task(), budget=_budget())

    assert run.findings == ()
    assert run.gaps == (f"{_id('fig')}: no valid reading",)


def test_too_many_nodes_makes_the_image_a_gap() -> None:
    nodes = [{"label": f"n{i}"} for i in range(41)]
    run = _worker([_diagram(nodes=nodes, edges=[])]).run(_task(), budget=_budget())

    assert run.findings == ()
    assert run.gaps == (f"{_id('fig')}: no valid reading",)


def test_an_irrelevant_image_gives_no_diagram_findings() -> None:
    reply = _diagram(relevant=False, bbox=None)
    run = _worker([reply]).run(_task(), budget=_budget())

    assert run.findings == ()
