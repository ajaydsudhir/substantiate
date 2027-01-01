from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from substantiate.agents.interfaces import (
    Bounds,
    VisualCandidate,
    WorkerRun,
    WorkerTask,
)
from substantiate.agents.reader import VisualReader
from substantiate.agents.scout import Scout
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.enums import (
    AnswerStatus,
    Modality,
    SourceType,
    VerificationStatus,
)
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.domain.investigation import EvidenceBundle, Stage
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier
from substantiate.orchestration.graph import build_graph
from substantiate.orchestration.run import run_investigation
from substantiate.orchestration.state import SourceFacts

TODAY = date(2026, 12, 1)
CHEAP = ("openai/gpt-6-luna",)
STRONG = ("openai/strong-model",)
QUERY = "does tool X support JSON output"
CLAIM = "Tool X supports JSON output."
PASSAGE = "Tool X returns JSON when asked."
PASSAGE_2 = "The Tool X manual lists a JSON output option."
INTERPRET = '{"query_type": "verification", "rationale": "checks a capability"}'
DECOMPOSE = (
    '{"questions": [{"question": "Tool X supports JSON output.", '
    '"claim_type": "capability"}]}'
)
CANDIDATE = (
    '{"candidates": [{"text": "Tool X supports JSON output.", '
    '"passage_labels": ["P1"]}]}'
)
SUPPORTS = '{"relationship_type": "supports", "explanation": "quoted part"}'
ADVISORY_YES = '{"answers_query": true, "reason": "the claim answers the query"}'
DRAFT = (
    '{"sentences": [{"text": "Tool X supports JSON output.", "claim_labels": ["C1"]}]}'
)
LIMITS = Limits(
    max_tokens=1_000_000,
    max_cost_usd=Decimal("10"),
    max_calls=500,
    max_seconds=1000.0,
)


class FixedWorker:
    """Returns the given evidence ids (possibly none), charging one call."""

    def __init__(self, name: str, evidence_ids: tuple[UUID, ...]) -> None:
        self.name = name
        self._ids = evidence_ids

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        budget = budget.charge(Usage(calls=1, cost_usd=Decimal("0.01")))
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=self.name,
            evidence_ids=self._ids,
            rationale="search",
        )
        return WorkerRun(bundle=bundle, budget=budget)


def _item(passage: str, origin: str) -> tuple[Evidence, SourceFacts]:
    item = Evidence(
        id=uuid4(),
        source_id=uuid4(),
        content=passage,
        modality=Modality.TEXT,
        extraction_method="test",
        content_hash=content_hash(passage),
    )
    facts = SourceFacts(
        origin=origin,
        source_type=SourceType.PEER_REVIEWED_PAPER,
        modality=Modality.TEXT,
        published_on=date(2026, 6, 1),
    )
    return item, facts


def _loader(*items: tuple[Evidence, SourceFacts]):
    table = {item.id: (item, facts) for item, facts in items}

    def load(ids):
        return {eid: table[eid] for eid in ids if eid in table}

    return load


def _client(replies: list[str]) -> tuple[StructuredClient, ScriptedCompleter]:
    completer = ScriptedCompleter(replies)
    client = StructuredClient(
        completer=completer,
        models={Tier.CHEAP: CHEAP, Tier.STRONG: STRONG},
        max_attempts=1,
    )
    return client, completer


def _workers(web: tuple[UUID, ...], scholarly: tuple[UUID, ...]):
    return {
        "scout": Scout(
            {
                "web": FixedWorker("web", web),
                "scholarly": FixedWorker("scholarly", scholarly),
            }
        ),
        "reader": FixedWorker("reader", ()),
    }


def test_two_independent_sources_run_end_to_end_to_a_strong_answer() -> None:
    first, first_facts = _item(PASSAGE, "doi:10.1000/tool-x-paper")
    second, second_facts = _item(PASSAGE_2, "doi:10.1000/tool-x-docs")
    # interpret, decompose, two cheap verdicts per pair (both orders), advisory
    client, completer = _client(
        [
            INTERPRET,
            DECOMPOSE,
            CANDIDATE,
            SUPPORTS,
            SUPPORTS,
            ADVISORY_YES,
            DRAFT,
        ]
    )
    graph = build_graph(
        client=client,
        workers=_workers((first.id,), (second.id,)),
        load=_loader((first, first_facts), (second, second_facts)),
        today=lambda: TODAY,
    )

    result = run_investigation(QUERY, limits=LIMITS, iteration_limit=3, graph=graph)

    assert result.answer_status is AnswerStatus.STRONG
    assert result.answer.startswith("Verified:")
    assert CLAIM in result.answer
    assert result.claims[0].verification_status is VerificationStatus.SUPPORTED
    assert len(completer.calls) == 7  # every scripted reply was used
    stages = {event.stage for event in result.trace}
    assert {
        Stage.INTERPRET,
        Stage.DECOMPOSE,
        Stage.PLAN,
        Stage.VERIFY,
        Stage.ASSESS,
        Stage.ANSWER,
    } <= stages
    assert result.spent.calls >= 2  # the two workers that were sent


def test_one_source_stops_after_the_round_that_found_nothing_new() -> None:
    # The verification query needs two independent sources; one is found.
    only, facts = _item(PASSAGE, "doi:10.1000/tool-x-paper")
    client, _ = _client([INTERPRET, DECOMPOSE, CANDIDATE, SUPPORTS, SUPPORTS, DRAFT])
    graph = build_graph(
        client=client,
        workers=_workers((only.id,), ()),
        load=_loader((only, facts)),
        today=lambda: TODAY,
    )

    result = run_investigation(QUERY, limits=LIMITS, iteration_limit=5, graph=graph)

    assert result.answer_status is AnswerStatus.LIMITED
    assert "needs 2 independent sources, has 1" in result.answer
    rounds = [e for e in result.trace if e.stage is Stage.PLAN]
    assert len(rounds) == 1
    # The short claim gets one follow-up search (232); it finds nothing new, so the
    # loop stops with the gap still open.
    refreshes = [e for e in result.trace if e.stage is Stage.REFRESH]
    assert [e.decision["searched"] for e in refreshes] == [True]


def test_no_evidence_still_ends_with_an_answer() -> None:
    # Nothing is found: the loop stalls in round one and the answer says so.
    client, completer = _client([INTERPRET, DECOMPOSE])
    graph = build_graph(
        client=client,
        workers=_workers((), ()),
        load=_loader(),
        today=lambda: TODAY,
    )

    result = run_investigation(QUERY, limits=LIMITS, iteration_limit=2, graph=graph)

    assert result.answer_status is AnswerStatus.NONE
    assert result.answer.startswith("No verified answer:")
    assert len(completer.calls) == 2  # no verification calls were needed
    assert "Gaps:" in result.answer  # the unanswered claim is listed, not dropped


def test_streamed_run_reports_each_stage_and_matches_the_plain_run() -> None:
    first, first_facts = _item(PASSAGE, "doi:10.1000/tool-x-paper")
    second, second_facts = _item(PASSAGE_2, "doi:10.1000/tool-x-docs")
    replies = [INTERPRET, DECOMPOSE, CANDIDATE, SUPPORTS, SUPPORTS]
    replies.append(ADVISORY_YES)
    replies.append(DRAFT)

    def build():
        client, _ = _client(list(replies))
        return build_graph(
            client=client,
            workers=_workers((first.id,), (second.id,)),
            load=_loader((first, first_facts), (second, second_facts)),
            today=lambda: TODAY,
        )

    events: list[dict[str, Any]] = []
    streamed = run_investigation(
        QUERY,
        limits=LIMITS,
        iteration_limit=3,
        graph=build(),
        on_stage=events.append,
    )
    plain = run_investigation(QUERY, limits=LIMITS, iteration_limit=3, graph=build())

    ends = [e["node"] for e in events if e["event"] == "end"]
    starts = [e["node"] for e in events if e["event"] == "start"]
    assert ends[0] == "interpret"
    assert ends[-1] == "answer"
    assert "verify" in ends
    # Every node that starts also finishes, in the same order.
    assert starts == ends
    assert {e["agent"] for e in events if e["node"] == "answer"} == {"writer"}
    assert streamed.answer == plain.answer
    assert streamed.answer_status == plain.answer_status
    assert len(streamed.relationships) == len(plain.relationships) > 0


def test_result_names_the_model_that_wrote_the_claims() -> None:
    # No evidence: the run still answers, and the claim text came from decompose.
    client, _ = _client([INTERPRET, DECOMPOSE])
    graph = build_graph(
        client=client,
        workers=_workers((), ()),
        load=_loader(),
        today=lambda: TODAY,
    )

    result = run_investigation(QUERY, limits=LIMITS, iteration_limit=2, graph=graph)

    assert result.generator_model == CHEAP[0]


def test_visual_worker_runs_for_every_claim_and_its_finding_is_verified() -> None:
    # The web search finds one passage; the visual worker reads one stored figure.
    # Both are verified, so the answer is strong. The vision model has its own client,
    # so its replies cannot interleave with the text model's replies.
    passage, passage_facts = _item(PASSAGE, "doi:10.1000/tool-x-paper")
    figure, figure_facts = _item(
        "Table 2: context window 8k", "doi:10.1000/tool-x-docs"
    )
    text_client, text_completer = _client(
        [
            INTERPRET,
            DECOMPOSE,
            CANDIDATE,
            SUPPORTS,
            SUPPORTS,
            ADVISORY_YES,
            DRAFT,
        ]
    )
    vision_completer = ScriptedCompleter(
        ['{"relevant": true, "reading": "context window 8k", "bbox": null}']
    )
    vision_client = StructuredClient(
        completer=vision_completer,
        models={Tier.VISION: ("gemini/gemini-2.5-flash-lite",)},
        max_attempts=1,
    )
    workers = {
        "scout": Scout(
            {
                "web": FixedWorker("web", (passage.id,)),
                "scholarly": FixedWorker("scholarly", ()),
            }
        ),
        "reader": VisualReader(
            vision_client, bounds=Bounds(max_steps=10, max_calls=10)
        ),
    }
    stored = VisualCandidate(evidence_id=figure.id, image=b"\x89PNG stored figure")
    graph = build_graph(
        client=text_client,
        workers=workers,
        load=_loader((passage, passage_facts), (figure, figure_facts)),
        today=lambda: TODAY,
        visual_for=lambda claim: (stored,),
    )

    result = run_investigation(QUERY, limits=LIMITS, iteration_limit=3, graph=graph)

    assert len(vision_completer.calls) == 1  # the visual worker ran on the claim
    assert vision_completer.calls[0].image_count == 1
    assert len(text_completer.calls) == 7  # every scripted text reply was used
    assert result.answer_status is AnswerStatus.STRONG
