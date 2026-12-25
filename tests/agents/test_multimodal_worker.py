import json
from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from substantiate.agents.interfaces import Bounds, VisualCandidate, WorkerTask
from substantiate.agents.multimodal import MultimodalWorker, VisualReading
from substantiate.domain.budget import Budget, Limits
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier

VISION = ("gemini/gemini-2.5-flash-lite",)
QUERY = "what is the context window of tool X"


def _budget(max_cost: str = "10") -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=100_000,
            max_cost_usd=Decimal(max_cost),
            max_calls=100,
            max_seconds=1000.0,
        )
    )


def _id(label: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"test-visual/{label}")


def _candidates(*labels: str) -> tuple[VisualCandidate, ...]:
    return tuple(
        VisualCandidate(evidence_id=_id(label), image=f"png-{label}".encode())
        for label in labels
    )


def _reply(**fields: object) -> str:
    return json.dumps(fields)


def _worker(replies, *, max_attempts: int = 1, max_calls: int = 10):
    completer = ScriptedCompleter(replies)
    client = StructuredClient(
        completer=completer,
        models={Tier.VISION: VISION},
        max_attempts=max_attempts,
    )
    worker = MultimodalWorker(client, bounds=Bounds(max_steps=50, max_calls=max_calls))
    return worker, completer


def _task(*candidates: VisualCandidate) -> WorkerTask:
    return WorkerTask(
        investigation_id=uuid4(),
        claim_id=None,
        query=QUERY,
        visual_candidates=candidates,
    )


def test_relevant_images_are_kept_with_their_box_and_reading() -> None:
    worker, completer = _worker(
        [
            _reply(
                relevant=True, reading="context window 200k", bbox=[0.1, 0.2, 0.5, 0.3]
            ),
            _reply(relevant=False, reading="", bbox=None),
        ]
    )
    run = worker.run(_task(*_candidates("p1", "p2")), budget=_budget())

    assert run.bundle.worker == "multimodal"
    assert run.bundle.evidence_ids == (_id("p1"),)
    assert run.findings[0].evidence_id == _id("p1")
    assert run.findings[0].bbox == (0.1, 0.2, 0.5, 0.3)
    assert run.findings[0].reading == "context window 200k"
    assert run.gaps == ()
    assert [call.image_count for call in completer.calls] == [1, 1]
    assert run.budget.spent.calls == 2


def test_text_only_task_makes_no_model_call() -> None:
    worker, completer = _worker([])
    run = worker.run(_task(), budget=_budget())

    assert completer.calls == []
    assert run.bundle.evidence_ids == ()
    assert run.gaps == ()


def test_call_bound_stops_further_reads() -> None:
    worker, completer = _worker(
        [_reply(relevant=True, reading="a", bbox=None)], max_calls=1
    )
    run = worker.run(_task(*_candidates("p1", "p2", "p3")), budget=_budget())

    assert len(completer.calls) == 1
    assert run.bundle.evidence_ids == (_id("p1"),)
    assert run.gaps == ("read stopped: call limit 1 reached",)


def test_box_outside_the_page_is_a_malformed_reply_and_a_gap() -> None:
    worker, _ = _worker(
        [
            _reply(relevant=True, reading="x", bbox=[0.5, 0.5, 0.4, 0.9]),
            _reply(relevant=True, reading="y", bbox=None),
        ]
    )
    run = worker.run(_task(*_candidates("bad", "good")), budget=_budget())

    assert run.gaps == (f"{_id('bad')}: no valid reading",)
    assert run.bundle.evidence_ids == (_id("good"),)


def test_unknown_key_in_reply_is_malformed() -> None:
    worker, _ = _worker([_reply(relevant=True, reading="x", bbox=None, tier="cheap")])
    run = worker.run(_task(*_candidates("p1")), budget=_budget())

    assert run.bundle.evidence_ids == ()
    assert run.gaps == (f"{_id('p1')}: no valid reading",)


def test_budget_exhaustion_stops_the_run() -> None:
    worker, completer = _worker(
        [
            _reply(relevant=True, reading="a", bbox=None),
            _reply(relevant=True, reading="b", bbox=None),
        ]
    )
    # One read costs 0.001 by default. A cost cap is checked only after the reply
    # (the price is unknown before the call), so the second read is sent, its cost
    # crosses the cap, and the run stops. The returned budget is the one before it.
    run = worker.run(_task(*_candidates("p1", "p2")), budget=_budget("0.001"))

    assert run.bundle.evidence_ids == (_id("p1"),)
    assert run.gaps == ("read stopped: budget exhausted",)
    assert len(completer.calls) == 2
    # The second call crossed the limit and was really sent, so its cost counts.
    assert run.budget.spent.cost_usd == Decimal("0.002")


def test_image_bytes_are_hidden_from_the_task_repr() -> None:
    candidate = VisualCandidate(evidence_id=_id("p1"), image=b"\x89PNG secret")
    assert b"PNG" not in repr(candidate).encode()


def test_visual_reading_rejects_box_outside_unit_square() -> None:
    try:
        VisualReading(relevant=True, bbox=(0.0, 0.0, 1.2, 0.5))
    except ValueError:
        return
    raise AssertionError("box outside the page was accepted")


def test_worker_reads_with_the_vision_tier() -> None:
    worker, completer = _worker([_reply(relevant=False, reading="", bbox=None)])
    worker.run(_task(*_candidates("p1")), budget=_budget())
    assert completer.calls[0].model == VISION[0]


def _web_worker(replies, web, *, max_calls: int = 10):
    completer = ScriptedCompleter(replies)
    client = StructuredClient(
        completer=completer,
        models={Tier.VISION: VISION},
        max_attempts=1,
    )
    worker = MultimodalWorker(
        client, bounds=Bounds(max_steps=50, max_calls=max_calls), web=web
    )
    return worker, completer


def test_web_images_are_searched_then_read_with_the_stored_ones() -> None:
    web_candidates = _candidates("web1")
    seen_queries: list[str] = []

    def web(query: str):
        seen_queries.append(query)
        return web_candidates, ("web image not fetched: TooLarge",)

    worker, completer = _web_worker(
        [_reply(relevant=True, reading="from the web", bbox=None)] * 2, web
    )
    run = worker.run(_task(*_candidates("stored1")), budget=_budget())

    assert seen_queries == [QUERY]
    assert [c.image_count for c in completer.calls] == [1, 1]
    assert _id("web1") in run.bundle.evidence_ids
    assert run.gaps == ("web image not fetched: TooLarge",)
    # One search and two reads, all under the call bound.
    assert run.budget.spent.calls == 2


def test_the_search_counts_against_the_call_bound() -> None:
    worker, completer = _web_worker(
        [], lambda query: (_candidates("web1"), ()), max_calls=1
    )

    run = worker.run(_task(*_candidates("stored1")), budget=_budget())

    assert completer.calls == []
    assert run.bundle.evidence_ids == ()
    assert run.gaps == ("read stopped: call limit 1 reached",)
