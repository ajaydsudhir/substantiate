"""Step 253: a run pauses at a decision point, and a restarted process resumes it.

The pause is a graph edge to END (ADR 0018). These tests check that the paused run
stops before the answer, that review off never pauses, and that a snapshot restored
into a fresh graph continues without asking the same question again.
"""

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import pytest
from pydantic import BaseModel

from substantiate.agents.interfaces import WorkerRun, WorkerTask
from substantiate.agents.scout import Scout
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.enums import (
    AnswerStatus,
    Modality,
    RelationshipType,
    SourceType,
)
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.domain.investigation import EvidenceBundle, Stage
from substantiate.domain.review import (
    ConfirmClaim,
    DropEvidence,
    RequestSearch,
    ReviewAction,
    ReviewReason,
    SelectEvidence,
)
from substantiate.llm.types import LLMResult, Tier
from substantiate.orchestration.decisions import apply_decision
from substantiate.orchestration.graph import build_graph
from substantiate.orchestration.run import (
    InvestigationResult,
    PausedRun,
    advance_investigation,
    resume_investigation,
    start_investigation,
)
from substantiate.orchestration.snapshot import decode, encode
from substantiate.orchestration.state import SourceFacts, initial_state, question_ids

TODAY = date(2026, 12, 1)
AT = datetime(2026, 12, 27, 10, 0, tzinfo=UTC)
QUERY = "does tool X support JSON output"
QUESTION = "Does tool X support JSON output?"
SUPPORTING = "Tool X returns JSON when asked."
CONTRADICTING = "Tool X does not support JSON output."
LIMITS = Limits(
    max_tokens=1_000_000,
    max_cost_usd=Decimal("10"),
    max_calls=500,
    max_seconds=1000.0,
)
REPLY = {
    "QueryInterpretation": {"query_type": "verification", "rationale": "capability"},
    "Decomposition": {
        "questions": [{"question": QUESTION, "claim_type": "capability"}],
        "sense_note": "",
    },
    "AdvisoryCheck": {"answers_query": True, "reason": "the claim answers the query"},
    "DraftBody": {
        "sentences": [{"text": "Tool X supports JSON.", "claim_labels": ["C1"]}]
    },
}


class Client:
    """Fake gateway that logs every model call by schema name. Candidates cite P1, the
    supporting passage. Each verdict is looked up by the passage text in the prompt."""

    def __init__(self, calls: list[str]) -> None:
        self.calls = calls
        self.verdicts = {
            SUPPORTING: RelationshipType.SUPPORTS,
            CONTRADICTING: RelationshipType.CONTRADICTS,
        }

    def generate(
        self,
        *,
        prompt: str,
        schema: type[BaseModel],
        tier: Tier,
        budget: Budget,
        images: Any = (),
        allowed_providers: Any = None,
    ) -> LLMResult[Any]:
        name = schema.__name__
        self.calls.append(name)
        if name == "CandidateSet":
            output = schema.model_validate(
                {"candidates": [{"text": QUESTION, "passage_labels": ["P1"]}]}
            )
        elif name == "RelationshipVerdict":
            text = next(
                t for t in self.verdicts if f"<evidence>{t}</evidence>" in prompt
            )
            output = schema.model_validate(
                {
                    "relationship_type": self.verdicts[text].value,
                    "explanation": "quoted",
                }
            )
        else:
            output = schema.model_validate_json(json.dumps(REPLY[name]))
        return LLMResult(
            output=output, model="fake/model", usage=Usage(), budget=budget
        )


class Worker:
    def __init__(
        self, name: str, calls: list[str], evidence_ids: tuple[UUID, ...]
    ) -> None:
        self.name = name
        self._calls = calls
        self._ids = evidence_ids

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        self._calls.append(f"retrieve:{self.name}")
        self._calls.append(f"query:{task.query}")
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=self.name,
            evidence_ids=self._ids,
            rationale="search",
        )
        return WorkerRun(bundle=bundle, budget=budget)


def _passage(text: str) -> Evidence:
    return Evidence(
        id=uuid5(NAMESPACE_URL, f"253/{text}"),
        source_id=uuid5(NAMESPACE_URL, f"253/src/{text}"),
        content=text,
        modality=Modality.TEXT,
        extraction_method="test",
        content_hash=content_hash(text),
    )


def _facts() -> SourceFacts:
    return SourceFacts(
        origin="doi:10.1000/tool-x",
        source_type=SourceType.PEER_REVIEWED_PAPER,
        modality=Modality.TEXT,
        published_on=TODAY,
    )


def _graph(calls: list[str]) -> Any:
    supporting, contradicting = _passage(SUPPORTING), _passage(CONTRADICTING)
    table = {supporting.id: supporting, contradicting.id: contradicting}
    return build_graph(
        client=Client(calls),
        workers={
            "scout": Scout(
                {
                    "web": Worker("web", calls, (supporting.id,)),
                    "scholarly": Worker("scholarly", calls, (contradicting.id,)),
                }
            ),
            "reader": Worker("reader", calls, ()),
        },
        load=lambda ids: {eid: (table[eid], _facts()) for eid in ids if eid in table},
        today=lambda: TODAY,
        investigate_contradictions=False,
    )


def _start(review: bool) -> dict[str, Any]:
    return dict(
        initial_state(
            investigation_id=uuid5(NAMESPACE_URL, "253/run"),
            session_id=uuid5(NAMESPACE_URL, "253/session"),
            query=QUERY,
            limits=LIMITS,
            iteration_limit=3,
            review=review,
        )
    )


def test_a_conflict_pauses_the_run_before_the_answer() -> None:
    calls: list[str] = []
    final = _graph(calls).invoke(_start(review=True), {"recursion_limit": 60})

    assert final["outcome"] == "awaiting_review"
    assert final["review_request"].reason is ReviewReason.CONFLICT
    assert final["trace"][-1].stage is Stage.REVIEW
    assert "DraftBody" not in calls
    assert "answer" not in final


def test_review_off_never_pauses() -> None:
    calls: list[str] = []
    final = _graph(calls).invoke(_start(review=False), {"recursion_limit": 60})

    assert final["outcome"] != "awaiting_review"
    assert final.get("review_request") is None
    assert all(event.stage is not Stage.REVIEW for event in final["trace"])
    assert final["answer"]


def test_a_restored_snapshot_resumes_and_never_repeats_a_decision() -> None:
    outcome = start_investigation(
        QUERY,
        limits=LIMITS,
        iteration_limit=3,
        graph=_graph([]),
        review=True,
    )
    keys: list[str] = []
    while isinstance(outcome, PausedRun):
        keys.append(outcome.request.key)
        # Each pause is saved as JSON, then resumed in a freshly built graph, as a
        # restarted process would.
        saved = json.loads(json.dumps(encode(outcome.state)))
        outcome = resume_investigation(
            decode(saved), iteration_limit=3, graph=_graph([])
        )
        assert len(keys) <= 3, "the run keeps pausing"

    assert keys[0].startswith("conflict:")
    assert len(set(keys)) == len(keys), "each decision point pauses once"
    assert isinstance(outcome, InvestigationResult)
    assert outcome.answer


def test_resume_refuses_a_run_that_is_not_paused() -> None:
    with pytest.raises(ValueError, match="not paused"):
        resume_investigation(
            {"review_request": None}, iteration_limit=3, graph=_graph([])
        )


def _decide(outcome: PausedRun, *actions: ReviewAction) -> Any:
    """What the service does on each decision: apply it to the saved state, then resume
    in a freshly built graph. A later decision point (for example a stall) is answered
    by confirming every claim, so the run ends and the test sees its result."""
    result: Any = advance_investigation(
        apply_decision(
            outcome.state, list(actions), session_id=uuid4(), at=AT, search_limit=2
        ),
        iteration_limit=3,
        graph=_graph([]),
    )
    while isinstance(result, PausedRun):
        questions = question_ids(result.state)
        confirm = [
            ConfirmClaim(claim_id=claim.id)
            for claim in result.state["claims"]
            if claim.id not in questions
        ]
        result = advance_investigation(
            apply_decision(
                result.state, confirm, session_id=uuid4(), at=AT, search_limit=2
            ),
            iteration_limit=3,
            graph=_graph([]),
        )
    return result


def _conflict_pause(calls: list[str]) -> PausedRun:
    outcome = start_investigation(
        QUERY, limits=LIMITS, iteration_limit=3, graph=_graph(calls), review=True
    )
    assert isinstance(outcome, PausedRun)
    return outcome


def test_a_selected_passage_labelled_contradicts_is_not_support() -> None:
    outcome = _conflict_pause([])
    claim_id = outcome.request.claim_id
    assert claim_id is not None, "a conflict names its claim"

    result = _decide(
        outcome,
        SelectEvidence(claim_id=claim_id, evidence_id=_passage(CONTRADICTING).id),
    )

    assert isinstance(result, InvestigationResult)
    labels = {
        rel.evidence_id: rel.relationship_type
        for rel in result.relationships
        if rel.claim_id == claim_id
    }
    assert labels[_passage(CONTRADICTING).id] is RelationshipType.CONTRADICTS
    assert result.answer_status is not AnswerStatus.STRONG


def test_dropping_the_contradiction_lets_the_claim_be_supported() -> None:
    outcome = _conflict_pause([])
    claim_id = outcome.request.claim_id
    assert claim_id is not None, "a conflict names its claim"

    result = _decide(
        outcome,
        DropEvidence(claim_id=claim_id, evidence_id=_passage(CONTRADICTING).id),
    )

    assert isinstance(result, InvestigationResult)
    assert all(
        rel.relationship_type is not RelationshipType.CONTRADICTS
        for rel in result.relationships
    )
    # One supporting source is short of the two the strong status needs (step 248).
    assert result.answer_status is AnswerStatus.LIMITED


def test_confirming_an_unsupported_claim_keeps_the_status_and_adds_the_note() -> None:
    outcome = _conflict_pause([])
    claim_id = outcome.request.claim_id
    assert claim_id is not None, "a conflict names its claim"

    result = _decide(
        outcome,
        DropEvidence(claim_id=claim_id, evidence_id=_passage(SUPPORTING).id),
        ConfirmClaim(claim_id=claim_id),
    )

    assert isinstance(result, InvestigationResult)
    # No supporting verdict appears for the claim, and the status is not raised by the
    # confirmation (ADR 0018, 255). The note says a reviewer confirmed it.
    supports = [
        rel
        for rel in result.relationships
        if rel.claim_id == claim_id
        and rel.relationship_type is RelationshipType.SUPPORTS
    ]
    assert supports == []
    assert result.answer_status is not AnswerStatus.STRONG
    assert "Reviewer confirmed:" in result.answer


def test_a_search_request_searches_the_claim_again_with_its_hint() -> None:
    outcome = _conflict_pause([])
    claim_id = outcome.request.claim_id
    assert claim_id is not None, "a conflict names its claim"
    calls: list[str] = []

    state = apply_decision(
        outcome.state,
        [RequestSearch(claim_id=claim_id, hint="release notes")],
        session_id=uuid4(),
        at=AT,
        search_limit=2,
    )
    advance_investigation(state, iteration_limit=3, graph=_graph(calls))

    assert any(
        event.startswith("query:") and event.endswith("release notes")
        for event in calls
    )


def test_a_decision_is_traced_as_a_human_action() -> None:
    outcome = _conflict_pause([])
    claim_id = outcome.request.claim_id
    assert claim_id is not None, "a conflict names its claim"

    result = _decide(outcome, ConfirmClaim(claim_id=claim_id))

    assert isinstance(result, InvestigationResult)
    human = [
        event
        for event in result.trace
        if event.stage is Stage.REVIEW and event.decision.get("actor") == "human"
    ]
    assert human, "the decision is in the trace"
    assert all(event.decision["actions"] for event in human)
