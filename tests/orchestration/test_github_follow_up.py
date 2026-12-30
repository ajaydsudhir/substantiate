from datetime import date
from decimal import Decimal
from uuid import uuid4

from substantiate.agents.interfaces import WorkerRun, WorkerTask
from substantiate.agents.scout import Scout
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.claims import Claim, EvidenceRelationship, RequiredEvidence
from substantiate.domain.enums import (
    AnswerStatus,
    Modality,
    RelationshipType,
    SourceType,
    VerificationMethod,
)
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.domain.investigation import EvidenceBundle
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier
from substantiate.orchestration.ablation import GITHUB_FOLLOW_UP as GITHUB_ONLY
from substantiate.orchestration.graph import build_graph
from substantiate.orchestration.run import run_investigation
from substantiate.orchestration.session_context import reuse_node
from substantiate.orchestration.state import (
    InvestigationState,
    SourceFacts,
    initial_state,
)
from substantiate.verification.relationship import status_for

TODAY = date(2026, 12, 1)
CHEAP = ("openai/gpt-6-luna",)
QUERY = "does tool X support JSON output"
CLAIM = "Tool X supports JSON output."
INTERPRET = '{"query_type": "verification", "rationale": "checks a capability"}'
DECOMPOSE = f'{{"questions": [{{"question": "{CLAIM}", "claim_type": "capability"}}]}}'
SUPPORTS = '{"relationship_type": "supports", "explanation": "quoted part"}'
CANDIDATE = (
    '{"candidates": [{"text": "Tool X supports JSON output.", '
    '"passage_labels": ["P1"]}]}'
)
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


def _evidence(text: str) -> Evidence:
    return Evidence(
        id=uuid4(),
        source_id=uuid4(),
        content=text,
        modality=Modality.TEXT,
        extraction_method="test",
        content_hash=content_hash(text),
    )


def _facts(origin: str, source_type: SourceType) -> SourceFacts:
    return SourceFacts(
        origin=origin,
        source_type=source_type,
        modality=Modality.TEXT,
        published_on=date(2026, 6, 1),
    )


def _claim() -> Claim:
    return Claim(
        id=uuid4(),
        investigation_id=uuid4(),
        text=CLAIM,
        claim_type="capability",
        required_evidence=RequiredEvidence(modalities=frozenset({Modality.TEXT})),
    )


def _verdict(claim_id, evidence_id) -> EvidenceRelationship:
    return EvidenceRelationship(
        claim_id=claim_id,
        evidence_id=evidence_id,
        relationship_type=RelationshipType.SUPPORTS,
        explanation="quoted",
        verification_method=VerificationMethod.MODEL,
        verification_status=status_for(RelationshipType.SUPPORTS),
        verifier_model="m",
        prompt_version="p",
    )


class GitHubScholarly:
    """Stands in for the GitHub-only scholarly worker: finds one new repo passage."""

    name = "scholarly"

    def __init__(self, evidence_id) -> None:
        self.calls = 0
        self._id = evidence_id

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        self.calls += 1
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=self.name,
            evidence_ids=(self._id,),
            rationale="github",
        )
        return WorkerRun(bundle=bundle, budget=budget.charge(Usage(calls=1)))


class Nothing:
    def __init__(self, name: str) -> None:
        self.name = name

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=self.name,
            evidence_ids=(),
            rationale="unused",
        )
        return WorkerRun(bundle=bundle, budget=budget)


def _state(claims) -> InvestigationState:
    state = initial_state(
        investigation_id=uuid4(),
        session_id=uuid4(),
        query=QUERY,
        limits=LIMITS,
        iteration_limit=3,
    )
    state["claims"] = list(claims)
    return state


def test_reuse_without_settling_keeps_the_claims_pending() -> None:
    old_claim, prior_evidence = _claim(), _evidence("Tool X returns JSON.")
    prior = [(CLAIM, _verdict(old_claim.id, prior_evidence.id))]

    def load(ids):
        return {
            prior_evidence.id: (
                prior_evidence,
                _facts("doi:1", SourceType.PEER_REVIEWED_PAPER),
            )
        }

    current = _claim()

    update = reuse_node(prior, load, settle=False)(_state([current]))

    assert "claims" not in update  # statuses are left for verify to settle
    (rel,) = update["relationships"]
    assert rel.claim_id == current.id
    assert rel.evidence_id == prior_evidence.id


def test_github_follow_up_searches_a_claim_that_earlier_evidence_supports() -> None:
    old_claim, prior_evidence = _claim(), _evidence("Tool X returns JSON.")
    new_repo = _evidence("Release v2.1 adds JSON mode.")
    prior = [(CLAIM, _verdict(old_claim.id, prior_evidence.id))]
    table = {
        prior_evidence.id: (
            prior_evidence,
            _facts("doi:1", SourceType.PEER_REVIEWED_PAPER),
        ),
        new_repo.id: (
            new_repo,
            _facts("https://github.com/acme/tool", SourceType.CODE_REPOSITORY),
        ),
    }
    scholarly = GitHubScholarly(new_repo.id)
    completer = ScriptedCompleter(
        [INTERPRET, DECOMPOSE, CANDIDATE, SUPPORTS, SUPPORTS, ADVISORY_YES, DRAFT]
    )
    client = StructuredClient(
        completer=completer,
        models={Tier.CHEAP: CHEAP, Tier.STRONG: CHEAP},
        max_attempts=1,
    )
    graph = build_graph(
        client=client,
        workers={
            "scout": Scout({"web": Nothing("web"), "scholarly": scholarly}),
            "multimodal": Nothing("multimodal"),
        },
        load=lambda ids: {i: table[i] for i in ids if i in table},
        today=lambda: TODAY,
        ablation=GITHUB_ONLY,
        prior=prior,
        settle_prior=False,
    )

    result = run_investigation(QUERY, limits=LIMITS, iteration_limit=3, graph=graph)

    assert scholarly.calls == 1  # searched although earlier evidence supports it
    assert result.answer_status is AnswerStatus.STRONG
    evidence_used = {rel.evidence_id for rel in result.relationships}
    assert evidence_used == {prior_evidence.id, new_repo.id}
    # Reused verdicts sat on the question, which extraction replaced. Every stored
    # verdict must belong to a stored claim, or the claim foreign key rejects it.
    claim_ids = {claim.id for claim in result.claims}
    assert all(rel.claim_id in claim_ids for rel in result.relationships)
