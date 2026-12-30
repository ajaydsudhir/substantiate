"""Step 251: the answer is drafted only after retrieval and extraction (ADR 0017).

The fakes route by schema name and log every call and every retrieval in one list, so
the order of model calls and searches is checked directly, not inferred from counts.
"""

import json
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

import pytest
from pydantic import BaseModel

from substantiate.agents.interfaces import WorkerRun, WorkerTask
from substantiate.agents.scout import Scout
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.enums import Modality, QueryType, RelationshipType, SourceType
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.domain.investigation import EvidenceBundle, Stage
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import LLMResult, MalformedOutputError, Tier
from substantiate.orchestration.graph import build_graph
from substantiate.orchestration.run import run_investigation
from substantiate.orchestration.state import SourceFacts
from substantiate.verification.decompose import decompose

TODAY = date(2026, 12, 1)
CHEAP = ("openai/gpt-6-luna",)
STRONG = ("openai/strong-model",)
QUERY = "does tool X support JSON output"
LIMITS = Limits(
    max_tokens=1_000_000,
    max_cost_usd=Decimal("10"),
    max_calls=500,
    max_seconds=1000.0,
)
QUESTION = "Does tool X support JSON output?"
PASSAGE = "Tool X returns JSON when asked."
PASSAGE_2 = "The Tool X manual lists a JSON output option."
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


class Log:
    """One ordered list of what happened: model calls by schema, and retrievals."""

    def __init__(self) -> None:
        self.events: list[str] = []


class RoutingClient:
    """Fake gateway. Candidates cite P1; each verdict is looked up by passage text."""

    def __init__(self, log: Log, verdicts: dict[str, RelationshipType]) -> None:
        self.log = log
        self.verdicts = verdicts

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
        self.log.events.append(name)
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
                    "explanation": "quoted part",
                }
            )
        else:
            output = schema.model_validate_json(json.dumps(REPLY[name]))
        return LLMResult(
            output=output, model="fake/model", usage=Usage(), budget=budget
        )


class LoggedWorker:
    def __init__(self, name: str, log: Log, evidence_ids: tuple[UUID, ...]) -> None:
        self.name = name
        self._log = log
        self._ids = evidence_ids

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        self._log.events.append(f"retrieve:{self.name}")
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=self.name,
            evidence_ids=self._ids,
            rationale="search",
        )
        return WorkerRun(bundle=bundle, budget=budget)


def _passage(text: str) -> Evidence:
    return Evidence(
        id=uuid5(NAMESPACE_URL, f"251/{text}"),
        source_id=uuid5(NAMESPACE_URL, f"251/src/{text}"),
        content=text,
        modality=Modality.TEXT,
        extraction_method="test",
        content_hash=content_hash(text),
    )


def test_drafting_happens_after_retrieval_and_extraction() -> None:
    first, second = _passage(PASSAGE), _passage(PASSAGE_2)
    log = Log()
    client = RoutingClient(
        log, {PASSAGE: RelationshipType.SUPPORTS, PASSAGE_2: RelationshipType.SUPPORTS}
    )
    workers = {
        "scout": Scout(
            {
                "web": LoggedWorker("web", log, (first.id,)),
                "scholarly": LoggedWorker("scholarly", log, (second.id,)),
            }
        ),
        "multimodal": LoggedWorker("multimodal", log, ()),
    }
    table = {first.id: first, second.id: second}
    graph = build_graph(
        client=client,
        workers=workers,
        load=lambda ids: {eid: (table[eid], _facts()) for eid in ids if eid in table},
        today=lambda: TODAY,
    )

    result = run_investigation(QUERY, limits=LIMITS, iteration_limit=3, graph=graph)

    events = log.events
    first_search = min(i for i, e in enumerate(events) if e.startswith("retrieve:"))
    # Before any search, the model only reads the query: interpret and decompose.
    assert set(events[:first_search]) <= {"QueryInterpretation", "Decomposition"}
    last_extract_call = max(
        i for i, e in enumerate(events) if e in {"CandidateSet", "RelationshipVerdict"}
    )
    draft_call = events.index("DraftBody")
    assert first_search < last_extract_call < draft_call

    stages = [event.stage for event in result.trace]
    assert stages.index(Stage.EXTRACT) < stages.index(Stage.ANSWER)
    assert stages.index(Stage.VERIFY) < stages.index(Stage.EXTRACT)

    assert result.answer_claim_ids, "the answer cites at least one claim"
    supported = {
        (rel.claim_id, rel.relationship_type)
        for rel in result.relationships
        if rel.relationship_type is RelationshipType.SUPPORTS
    }
    for claim_id in result.answer_claim_ids:
        assert (claim_id, RelationshipType.SUPPORTS) in supported


def test_decomposition_with_a_factual_statement_is_refused() -> None:
    # A question that also states an answer carries an extra key, which the schema
    # forbids. The reply is refused, so no statement can become a claim.
    reply = json.dumps(
        {
            "questions": [
                {
                    "question": QUESTION,
                    "claim_type": "capability",
                    "text": "Tool X supports JSON output.",
                }
            ]
        }
    )
    completer = ScriptedCompleter([reply])
    client = StructuredClient(
        completer=completer,
        models={Tier.CHEAP: CHEAP},
        max_attempts=1,
    )
    budget = Budget(limits=LIMITS)

    with pytest.raises(MalformedOutputError):
        decompose(QUERY, QueryType.VERIFICATION, client=client, budget=budget)


def _facts() -> SourceFacts:
    return SourceFacts(
        origin="doi:10.1000/tool-x",
        source_type=SourceType.PEER_REVIEWED_PAPER,
        modality=Modality.TEXT,
        published_on=TODAY,
    )
