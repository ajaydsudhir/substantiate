from datetime import date
from decimal import Decimal
from uuid import uuid4

from substantiate.domain.budget import Limits
from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.enums import (
    Modality,
    RelationshipType,
    SourceType,
    VerificationMethod,
    VerificationStatus,
)
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.domain.investigation import Stage
from substantiate.orchestration.dispatch import ASSESS_NODE, dispatch
from substantiate.orchestration.session_context import (
    normalise_claim_text,
    reuse_node,
)
from substantiate.orchestration.state import (
    InvestigationState,
    SourceFacts,
    initial_state,
)
from substantiate.verification.relationship import status_for

QUERY = "does tool X support JSON output"
PRIOR_TEXT = "Tool X supports JSON output."
EVIDENCE_TEXT = "Tool X returns JSON when asked."
PUBLISHED = date(2026, 6, 1)


def _state(claims: list[Claim]) -> InvestigationState:
    state = initial_state(
        investigation_id=uuid4(),
        session_id=uuid4(),
        query=QUERY,
        limits=Limits(
            max_tokens=100_000,
            max_cost_usd=Decimal("5"),
            max_calls=50,
            max_seconds=600.0,
        ),
        iteration_limit=3,
    )
    state["claims"] = claims
    state["iteration"] = 1
    return state


def _claim(text: str) -> Claim:
    return Claim(
        id=uuid4(),
        investigation_id=uuid4(),
        text=text,
        claim_type="capability",
    )


def _verdict(
    evidence_id, kind: RelationshipType = RelationshipType.SUPPORTS
) -> EvidenceRelationship:
    return EvidenceRelationship(
        claim_id=uuid4(),  # the earlier claim's id; reuse rewrites it
        evidence_id=evidence_id,
        relationship_type=kind,
        explanation="quoted",
        verification_method=VerificationMethod.MODEL,
        verification_status=status_for(kind),
        verifier_model="m",
        prompt_version="p",
    )


def _loader(evidence_id):
    text = EVIDENCE_TEXT
    item = Evidence(
        id=evidence_id,
        source_id=uuid4(),
        content=text,
        modality=Modality.TEXT,
        extraction_method="test",
        content_hash=content_hash(text),
    )
    facts = SourceFacts(
        origin="doi:10.1000/tool-x",
        source_type=SourceType.PEER_REVIEWED_PAPER,
        modality=Modality.TEXT,
        published_on=PUBLISHED,
    )

    def load(ids):
        return {eid: (item, facts) for eid in ids if eid == evidence_id}

    return load


def test_matching_claim_reuses_the_earlier_verdict_and_skips_search() -> None:
    evidence_id = uuid4()
    prior = [(PRIOR_TEXT, _verdict(evidence_id))]
    claim = _claim("  tool x SUPPORTS json output.  ")
    state = _state([claim])

    update = reuse_node(prior, _loader(evidence_id))(state)

    (reused,) = update["relationships"]
    assert reused.claim_id == claim.id
    assert reused.evidence_id == evidence_id
    assert update["claims"][0].verification_status is VerificationStatus.SUPPORTED
    assert evidence_id in update["sources"]
    (event,) = update["trace"]
    assert event.stage is Stage.RETRIEVE
    assert event.decision == {"reused_verdicts": 1}

    # Dispatch sees a supported claim and sends no worker: no new search.
    state.update(update)  # ty: ignore[invalid-argument-type]  # node returns a plain dict
    assert dispatch(state) == ASSESS_NODE


def test_claim_with_different_wording_is_not_matched() -> None:
    evidence_id = uuid4()
    prior = [(PRIOR_TEXT, _verdict(evidence_id))]
    state = _state([_claim("Tool X supports JSON output in streaming mode.")])

    assert reuse_node(prior, _loader(evidence_id))(state) == {}


def test_contradicting_earlier_verdict_is_reused_as_a_contradiction() -> None:
    evidence_id = uuid4()
    prior = [(PRIOR_TEXT, _verdict(evidence_id, RelationshipType.CONTRADICTS))]
    state = _state([_claim(PRIOR_TEXT)])

    update = reuse_node(prior, _loader(evidence_id))(state)

    # A reused verdict that contradicts the claim makes the claim contradicted.
    assert update["claims"][0].verification_status is VerificationStatus.CONTRADICTED


def test_normalisation_folds_case_and_whitespace_only() -> None:
    assert normalise_claim_text("  Tool   X\nsupports ") == "tool x supports"
    assert normalise_claim_text("Tool X") != normalise_claim_text("Tool X supports")


def test_same_evidence_from_two_earlier_runs_is_reused_once() -> None:
    # Regression: two earlier runs with the same claim text copied the verdict twice.
    evidence_id = uuid4()
    prior = [
        (PRIOR_TEXT, _verdict(evidence_id)),
        (PRIOR_TEXT, _verdict(evidence_id)),
    ]
    claim = _claim(PRIOR_TEXT)

    update = reuse_node(prior, _loader(evidence_id))(_state([claim]))

    assert [r.evidence_id for r in update["relationships"]] == [evidence_id]
    assert update["relationships"][0].claim_id == claim.id
