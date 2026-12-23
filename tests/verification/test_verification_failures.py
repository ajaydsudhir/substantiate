"""Failure modes of the verification stages.

Each must end as a named outcome (a typed error, a placeholder, or a skipped
step), never as an unhandled crash.
"""

import json
from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest

from substantiate.domain.budget import Budget, Limits
from substantiate.domain.claims import Claim, TemporalScope
from substantiate.domain.enums import (
    AnswerStatus,
    Modality,
    RelationshipType,
    SourceType,
    VerificationStatus,
)
from substantiate.domain.evidence import Evidence, Source, content_hash
from substantiate.evaluation.baselines import VerifiedRagVariant
from substantiate.evaluation.dataset import Question
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier, TransientError
from substantiate.retrieval.filters import Filters
from substantiate.verification.answer import STATEMENTS
from substantiate.verification.cascade import verify_with_cascade
from substantiate.verification.contradiction import Stance, detect
from substantiate.verification.relationship import VerificationFailed, verify_pair
from substantiate.verification.version import (
    VersionStatus,
    check_date_and_version,
    version_status,
)

CHEAP = ("gemini/gemini-2.5-flash-lite", "openai/gpt-6-luna")
STRONG = ("anthropic/claude-haiku-5-5",)
INVESTIGATION = UUID("00000000-0000-4000-8000-000000000001")
TEXT = "The model reaches 91.2 percent accuracy."


def budget() -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=500_000,
            max_cost_usd=Decimal("5"),
            max_calls=100,
            max_seconds=600.0,
        )
    )


def claim() -> Claim:
    return Claim(
        id=UUID("00000000-0000-4000-8000-000000000003"),
        investigation_id=INVESTIGATION,
        text="The model reaches 91 percent accuracy.",
        claim_type="numeric",
    )


def evidence() -> Evidence:
    return Evidence(
        id=UUID("00000000-0000-4000-8000-000000000004"),
        source_id=UUID("00000000-0000-4000-8000-000000000002"),
        content=TEXT,
        modality=Modality.TEXT,
        extraction_method="test",
        content_hash=content_hash(TEXT),
    )


def verdict(label: str) -> str:
    return json.dumps({"relationship_type": label, "explanation": "quote"})


def test_malformed_output_on_every_tier_ends_as_verification_failed() -> None:
    completer = ScriptedCompleter(["bad"] * 3 + ["bad"] * 3 + ["bad"] * 3 + ["bad"] * 3)
    client = StructuredClient(
        completer=completer, models={Tier.CHEAP: CHEAP[:1], Tier.STRONG: STRONG}
    )
    # Two cheap rounds and one strong round, each malformed, end as a failure.
    with pytest.raises(VerificationFailed) as failed:
        verify_with_cascade(claim(), evidence(), client=client, budget=budget())
    assert failed.value.budget.spent.calls >= 3


def test_timeout_on_one_model_falls_back_to_the_next_in_the_tier() -> None:
    completer = ScriptedCompleter([TransientError("timeout"), verdict("supports")])
    client = StructuredClient(completer=completer, models={Tier.CHEAP: CHEAP})

    relationship, _ = verify_pair(claim(), evidence(), client=client, budget=budget())

    assert relationship.verifier_model == CHEAP[1]
    assert relationship.relationship_type is RelationshipType.SUPPORTS


def test_timeout_on_every_model_ends_as_verification_failed() -> None:
    completer = ScriptedCompleter([TransientError("timeout")] * 2)
    client = StructuredClient(completer=completer, models={Tier.CHEAP: CHEAP})

    with pytest.raises(VerificationFailed):
        verify_pair(claim(), evidence(), client=client, budget=budget())


class _EmptyRetriever:
    name = "empty"

    def retrieve(self, query: str, filters: Filters, k: int) -> list:
        return []


def test_empty_evidence_means_no_verdict_calls_and_status_none() -> None:
    completer = ScriptedCompleter([])
    client = StructuredClient(
        completer=completer, models={Tier.CHEAP: CHEAP, Tier.STRONG: STRONG}
    )
    variant = VerifiedRagVariant(client, _EmptyRetriever())

    answer = variant.answer(
        Question(id="q", dataset="t", text="Anything?"), budget=budget()
    )

    assert completer.calls == []
    assert answer.text.startswith(STATEMENTS[AnswerStatus.NONE])


def test_mirror_records_with_conflicting_verdicts_count_as_one_work() -> None:
    # One paper, two providers: one says it supports the claim, one says it contradicts.
    report = detect(
        [
            Stance("arxiv:2401.00001", RelationshipType.SUPPORTS),
            Stance(
                "https://www.arxiv.org/abs/2401.00001", RelationshipType.CONTRADICTS
            ),
        ]
    )
    assert report.supporting_works == report.contradicting_works == {"arxiv:2401.00001"}
    assert report.contested  # disagreement inside one source is reported, not resolved


def test_conflicting_version_from_a_mirror_is_not_usable_for_the_claim() -> None:
    mirror = Source(
        id=UUID("00000000-0000-4000-8000-000000000005"),
        source_type=SourceType.CODE_REPOSITORY,
        origin="https://github.com/example/tool",
        published_on=date(2026, 6, 1),
        version="2.9",
    )
    check = check_date_and_version(TemporalScope(), mirror, "3.0", date(2026, 12, 22))
    assert version_status("3.0", "2.9") is VersionStatus.DIFFERENT
    assert check.usable is False
    assert check.version is VersionStatus.DIFFERENT


def test_verdict_status_is_never_supported_for_a_contradiction() -> None:
    completer = ScriptedCompleter([verdict("contradicts")])
    client = StructuredClient(completer=completer, models={Tier.CHEAP: CHEAP[:1]})
    relationship, _ = verify_pair(claim(), evidence(), client=client, budget=budget())
    assert relationship.verification_status is VerificationStatus.CONTRADICTED
