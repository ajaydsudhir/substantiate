from decimal import Decimal
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from substantiate.agents.writer import MAX_PASSAGES, CandidateSet
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.claims import Claim
from substantiate.domain.enums import (
    Modality,
    RelationshipType,
    SourceTier,
    VerificationStatus,
)
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.llm.types import LLMError, LLMResult, MalformedOutputError
from substantiate.verification.extraction import (
    Extraction,
    candidate_status,
    extract_claims,
)
from substantiate.verification.relationship import RelationshipVerdict

INVESTIGATION = uuid5(NAMESPACE_URL, "extraction/investigation")


def budget() -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=100_000,
            max_cost_usd=Decimal("1"),
            max_calls=500,
            max_seconds=600.0,
        )
    )


def passage(text: str) -> Evidence:
    return Evidence(
        id=uuid5(NAMESPACE_URL, f"extraction/{text}"),
        source_id=uuid5(NAMESPACE_URL, "extraction/source"),
        content=text,
        modality=Modality.TEXT,
        extraction_method="test",
        content_hash=content_hash(text),
    )


def question() -> Claim:
    return Claim(
        id=uuid5(NAMESPACE_URL, "extraction/question"),
        investigation_id=INVESTIGATION,
        text="How many rooms?",
        claim_type="numeric",
    )


class RoutingClient:
    """Fake gateway. Proposals come from `candidates`; each verdict is looked up by
    the passage text in the prompt. A label of None makes the verdict malformed."""

    def __init__(
        self,
        candidates: list[dict[str, Any]],
        verdicts: dict[str, RelationshipType | None],
        *,
        proposal_fails: bool = False,
    ) -> None:
        self.candidates = candidates
        self.verdicts = verdicts
        self.proposal_fails = proposal_fails
        self.prompts: list[str] = []
        self.verdict_calls = 0

    def generate(
        self,
        *,
        prompt: str,
        schema: type,
        tier: Any,
        budget: Budget,
        images: Any = (),
        allowed_providers: Any = None,
    ) -> LLMResult[Any]:
        self.prompts.append(prompt)
        if schema is CandidateSet:
            if self.proposal_fails:
                raise LLMError("provider down", budget=budget)
            output = CandidateSet.model_validate({"candidates": self.candidates})
        else:
            self.verdict_calls += 1
            text = next(
                t for t in self.verdicts if f"<evidence>{t}</evidence>" in prompt
            )
            label = self.verdicts[text]
            if label is None:
                raise MalformedOutputError("bad verdict", budget=budget)
            output = RelationshipVerdict(
                relationship_type=label, explanation="quoted evidence"
            )
        return LLMResult(output=output, model="fake", usage=Usage(), budget=budget)


def run(client: RoutingClient, passages: list[Evidence]):  # type: ignore[no-untyped-def]
    return extract_claims(question(), passages, client=client, budget=budget())


def test_supported_candidate_becomes_a_claim_linked_to_its_passage() -> None:
    a = passage("The house has 4 rooms.")
    client = RoutingClient(
        [{"text": "The house has 4 rooms.", "passage_labels": ["P1"]}],
        {a.content: RelationshipType.SUPPORTS},
    )

    result = run(client, [a])

    assert len(result.claims) == 1
    claim = result.claims[0]
    assert claim.verification_status is VerificationStatus.SUPPORTED
    assert claim.investigation_id == INVESTIGATION
    assert [r.claim_id for r in result.relationships] == [claim.id]
    assert [r.evidence_id for r in result.relationships] == [a.id]


def test_unknown_passage_label_is_dropped_and_reported() -> None:
    a = passage("The house has 4 rooms.")
    client = RoutingClient(
        [{"text": "The house has 4 rooms.", "passage_labels": ["P1", "P9"]}],
        {a.content: RelationshipType.SUPPORTS},
    )

    result = run(client, [a])

    assert len(result.claims) == 1
    assert {r.evidence_id for r in result.relationships} == {a.id}
    assert any("unknown passage" in gap for gap in result.gaps)


def test_candidate_with_only_unknown_labels_is_not_judged() -> None:
    a = passage("The house has 4 rooms.")
    client = RoutingClient(
        [{"text": "The house has 4 rooms.", "passage_labels": ["P7"]}],
        {a.content: RelationshipType.SUPPORTS},
    )

    result = run(client, [a])

    assert result.claims == ()
    assert client.verdict_calls == 0


def test_candidate_contradicted_by_another_passage_is_kept_as_a_conflict() -> None:
    a = passage("The house has 4 rooms.")
    b = passage("The house has 5 rooms.")
    client = RoutingClient(
        [{"text": "The house has 4 rooms.", "passage_labels": ["P1"]}],
        {a.content: RelationshipType.SUPPORTS, b.content: RelationshipType.CONTRADICTS},
    )

    result = run(client, [a, b])

    (claim,) = result.claims
    assert claim.verification_status is VerificationStatus.CONTRADICTED
    assert {r.relationship_type for r in result.relationships} == {
        RelationshipType.SUPPORTS,
        RelationshipType.CONTRADICTS,
    }


def test_failed_verdict_rejects_the_candidate() -> None:
    a = passage("The house has 4 rooms.")
    b = passage("The house has 5 rooms.")
    client = RoutingClient(
        [{"text": "The house has 4 rooms.", "passage_labels": ["P1"]}],
        {a.content: RelationshipType.SUPPORTS, b.content: None},
    )

    result = run(client, [a, b])

    assert result.claims == ()
    assert any("no verdict" in gap for gap in result.gaps)


def test_prompt_holds_only_the_retrieved_passages_within_the_cap() -> None:
    passages = [passage(f"passage number {i}") for i in range(MAX_PASSAGES + 2)]
    client = RoutingClient([], {})

    result = run(client, passages)

    prompt = client.prompts[0]
    assert any("not used" in gap for gap in result.gaps)
    assert f'label="P{MAX_PASSAGES}"' in prompt
    assert f'label="P{MAX_PASSAGES + 1}"' not in prompt
    assert f"passage number {MAX_PASSAGES - 1}" in prompt
    assert f"passage number {MAX_PASSAGES}<" not in prompt


def test_failed_proposal_gives_no_claims_and_a_gap() -> None:
    a = passage("The house has 4 rooms.")
    client = RoutingClient([], {}, proposal_fails=True)

    result = run(client, [a])

    assert result.claims == ()
    assert result.gaps == (f"extraction failed for question {question().id}",)


def test_candidate_status_needs_a_cited_support_and_marks_conflicts() -> None:
    supported = VerificationStatus.SUPPORTED
    assert candidate_status([RelationshipType.SUPPORTS], []) is supported
    assert candidate_status([RelationshipType.PARTIALLY_SUPPORTS], []) is None
    assert (
        candidate_status([RelationshipType.SUPPORTS], [RelationshipType.CONTRADICTS])
        is VerificationStatus.CONTRADICTED
    )
    assert candidate_status([RelationshipType.CONTRADICTS], []) is None


def _conflict(
    primary_text: str,
    secondary_text: str,
    verdict_of_primary: RelationshipType,
    verdict_of_secondary: RelationshipType,
) -> Extraction:
    a, b = passage(primary_text), passage(secondary_text)
    client = RoutingClient(
        [{"text": primary_text, "passage_labels": ["P1", "P2"]}],
        {a.content: verdict_of_primary, b.content: verdict_of_secondary},
    )
    tiers = {a.id: SourceTier.PRIMARY, b.id: SourceTier.SECONDARY}
    return extract_claims(
        question(), [a, b], client=client, budget=budget(), tier_of=tiers.__getitem__
    )


def test_primary_support_decides_over_a_secondary_contradiction() -> None:
    result = _conflict(
        "The house has 4 rooms.",
        "The house has 5 rooms, per a blog.",
        RelationshipType.SUPPORTS,
        RelationshipType.CONTRADICTS,
    )

    (claim,) = result.claims
    assert claim.verification_status is VerificationStatus.SUPPORTED
    assert {r.relationship_type for r in result.relationships} == {
        RelationshipType.SUPPORTS,
        RelationshipType.CONTRADICTS,
    }


def test_primary_contradiction_still_marks_the_claim_contradicted() -> None:
    result = _conflict(
        "The house has 4 rooms.",
        "The house has 5 rooms, per a blog.",
        RelationshipType.CONTRADICTS,
        RelationshipType.SUPPORTS,
    )

    (claim,) = result.claims
    assert claim.verification_status is VerificationStatus.CONTRADICTED


def test_without_tiers_the_conflict_rule_is_unchanged() -> None:
    a, b = passage("The house has 4 rooms."), passage("The house has 5 rooms.")
    client = RoutingClient(
        [{"text": "The house has 4 rooms.", "passage_labels": ["P1", "P2"]}],
        {a.content: RelationshipType.SUPPORTS, b.content: RelationshipType.CONTRADICTS},
    )

    (claim,) = run(client, [a, b]).claims

    assert claim.verification_status is VerificationStatus.CONTRADICTED


def test_status_demotes_a_conflict_only_for_primary_support() -> None:
    sup, con = RelationshipType.SUPPORTS, RelationshipType.CONTRADICTS
    demoted = candidate_status(
        [sup], [sup, con], primary_support=True, primary_contradiction=False
    )
    kept = candidate_status(
        [sup], [sup, con], primary_support=True, primary_contradiction=True
    )
    default = candidate_status([sup], [sup, con])

    assert demoted is VerificationStatus.SUPPORTED
    assert kept is VerificationStatus.CONTRADICTED
    assert default is VerificationStatus.CONTRADICTED
