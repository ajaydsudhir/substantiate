"""Chart values read by the Reader's vision tool (task 9.2). Fake client only."""

import json
from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from substantiate.agents.interfaces import Bounds, VisualCandidate, WorkerTask
from substantiate.agents.reader import VIS_PROMPT, VisualReader
from substantiate.domain.budget import Budget, Limits
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier

VISION = ("gemini/gemini-2.5-flash-lite",)
QUERY = "revenue by year"
BOX = [0.1, 0.2, 0.9, 0.8]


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
    return uuid5(NAMESPACE_URL, f"test-chart/{label}")


def _worker(replies: list[str]) -> tuple[VisualReader, ScriptedCompleter]:
    completer = ScriptedCompleter(replies)
    client = StructuredClient(
        completer=completer, models={Tier.VISION: VISION}, max_attempts=1
    )
    return VisualReader(client, bounds=Bounds(max_steps=50, max_calls=10)), completer


def _task() -> WorkerTask:
    return WorkerTask(
        investigation_id=uuid4(),
        claim_id=None,
        query=QUERY,
        visual_candidates=(VisualCandidate(evidence_id=_id("fig"), image=b"png"),),
    )


def _chart_reply(**overrides: object) -> str:
    fields: dict[str, object] = {
        "relevant": True,
        "reading": "Revenue bars for 2023 and 2024",
        "bbox": BOX,
        "x_label": "Year",
        "y_label": "Revenue (USD bn)",
        "values": [
            {"series": "Revenue", "category": "2023", "value": 120.5, "unit": "bn"},
            {"series": "Revenue", "category": "2024", "value": 131, "unit": "bn"},
        ],
    }
    fields.update(overrides)
    return json.dumps(fields)


def test_each_printed_value_is_a_finding_with_the_figure_box() -> None:
    worker, _ = _worker([_chart_reply()])
    run = worker.run(_task(), budget=_budget())

    values = run.findings[1:]
    assert [f.reading for f in values] == [
        "Revenue, 2023 = 120.5 bn (Revenue (USD bn) by Year)",
        "Revenue, 2024 = 131 bn (Revenue (USD bn) by Year)",
    ]
    assert {f.bbox for f in run.findings} == {(0.1, 0.2, 0.9, 0.8)}
    assert {f.evidence_id for f in run.findings} == {_id("fig")}


def test_the_general_reading_is_kept_before_the_values() -> None:
    worker, _ = _worker([_chart_reply()])
    run = worker.run(_task(), budget=_budget())

    assert run.findings[0].reading == "Revenue bars for 2023 and 2024"
    assert run.bundle.evidence_ids == (_id("fig"),)


def test_a_reply_without_values_gives_only_the_general_finding() -> None:
    worker, _ = _worker(
        [json.dumps({"relevant": True, "reading": "a photo", "bbox": BOX})]
    )
    run = worker.run(_task(), budget=_budget())

    assert [f.reading for f in run.findings] == ["a photo"]
    assert run.gaps == ()


def test_values_of_an_irrelevant_image_are_ignored() -> None:
    worker, _ = _worker([_chart_reply(relevant=False, bbox=None)])
    run = worker.run(_task(), budget=_budget())

    assert run.findings == ()
    assert run.bundle.evidence_ids == ()


def test_a_value_that_is_not_a_number_makes_the_image_a_gap() -> None:
    bad = _chart_reply(
        values=[{"series": "Share", "category": "A", "value": "12%", "unit": ""}]
    )
    worker, _ = _worker([bad])
    run = worker.run(_task(), budget=_budget())

    assert run.findings == ()
    assert run.gaps == (f"{_id('fig')}: no valid reading",)


def test_more_than_the_value_limit_makes_the_image_a_gap() -> None:
    many = [{"series": "s", "category": str(i), "value": i} for i in range(21)]
    worker, _ = _worker([_chart_reply(values=many)])
    run = worker.run(_task(), budget=_budget())

    assert run.findings == ()
    assert run.gaps == (f"{_id('fig')}: no valid reading",)


def test_prompt_forbids_estimating_values_from_geometry() -> None:
    assert "printed" in VIS_PROMPT
    assert "length" in VIS_PROMPT
