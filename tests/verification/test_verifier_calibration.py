import json
from decimal import Decimal

import pytest

from substantiate.domain.budget import Budget, Limits
from substantiate.domain.enums import RelationshipType
from substantiate.evaluation.claim_pairs import LabelledPair
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier
from substantiate.verification.calibration import (
    Outcome,
    calibrate,
    report,
    score,
    to_domain,
)

CHEAP = ("gemini/gemini-2.5-flash-lite",)


def budget() -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=1_000_000,
            max_cost_usd=Decimal("10"),
            max_calls=1000,
            max_seconds=3600.0,
        )
    )


def pair(
    pair_id: str,
    gold: RelationshipType,
    text: str | None = "Some evidence text.",
    kind: str = "text",
) -> LabelledPair:
    return LabelledPair(
        dataset="fixture",
        pair_id=pair_id,
        claim=f"claim {pair_id}",
        gold=gold,
        source_label="x",
        lossy=False,
        evidence_kind=kind,
        evidence_ref=pair_id,
        evidence_text=text,
    )


def reply(label: str) -> str:
    return json.dumps({"relationship_type": label, "explanation": "quote"})


def client_for(completer: ScriptedCompleter, max_attempts: int = 3) -> StructuredClient:
    return StructuredClient(
        completer=completer, models={Tier.CHEAP: CHEAP}, max_attempts=max_attempts
    )


def test_image_only_pairs_cannot_be_turned_into_domain_objects() -> None:
    with pytest.raises(ValueError, match="text evidence"):
        to_domain(pair("p1", RelationshipType.SUPPORTS, text=None))


def test_image_only_pairs_are_skipped_and_counted() -> None:
    completer = ScriptedCompleter([reply("supports")])
    outcomes, skipped, _, _ = score(
        [
            pair("p1", RelationshipType.SUPPORTS, text=None),
            pair("p2", RelationshipType.SUPPORTS),
        ],
        client=client_for(completer),
        budget=budget(),
    )
    assert skipped == 1
    assert len(outcomes) == 1
    assert len(completer.calls) == 1


def test_perfect_verifier_scores_one() -> None:
    completer = ScriptedCompleter([reply("supports"), reply("contradicts")])
    outcomes, skipped, _, _ = score(
        [
            pair("p1", RelationshipType.SUPPORTS),
            pair("p2", RelationshipType.CONTRADICTS),
        ],
        client=client_for(completer),
        budget=budget(),
    )
    result = report("fixture", outcomes, skipped)
    assert result.macro_f1 == pytest.approx(1.0)
    assert result.accuracy is not None and result.accuracy.mean == 1.0


def test_macro_f1_is_hand_computed_over_gold_labels_only() -> None:
    # supports: tp 2, fp 1, fn 0 -> F1 0.8. contradicts: tp 1, fp 0, fn 1 -> 2/3.
    outcomes = [
        Outcome("1", RelationshipType.SUPPORTS, RelationshipType.SUPPORTS, False),
        Outcome("2", RelationshipType.SUPPORTS, RelationshipType.SUPPORTS, False),
        Outcome("3", RelationshipType.CONTRADICTS, RelationshipType.CONTRADICTS, False),
        Outcome("4", RelationshipType.CONTRADICTS, RelationshipType.SUPPORTS, False),
    ]
    result = report("fixture", outcomes, 0)
    assert result.macro_f1 == pytest.approx((0.8 + 2 / 3) / 2)
    assert result.confusion["supports"]["supports"] == 2
    assert result.confusion["contradicts"]["supports"] == 1
    # Unused relationship types still appear as matrix rows, at zero, but they
    # do not enter the average.
    assert result.confusion["partially_supports"]["partially_supports"] == 0


def test_a_type_outside_the_binary_labels_is_an_error() -> None:
    outcomes = [
        Outcome(
            "1", RelationshipType.SUPPORTS, RelationshipType.PARTIALLY_SUPPORTS, False
        )
    ]
    result = report("fixture", outcomes, 0)
    assert result.macro_f1 == 0.0
    assert result.confusion["supports"]["partially_supports"] == 1


def test_failed_verdicts_count_as_wrong_and_are_reported() -> None:
    completer = ScriptedCompleter(
        [reply("supports")] + ["bad"] * 3  # second pair: three malformed replies
    )
    outcomes, skipped, _, _ = score(
        [pair("p1", RelationshipType.SUPPORTS), pair("p2", RelationshipType.SUPPORTS)],
        client=client_for(completer),
        budget=budget(),
    )
    result = report("fixture", outcomes, skipped)
    assert result.failed == 1
    assert result.accuracy is not None and result.accuracy.mean == 0.5


def test_each_dataset_is_reported_separately() -> None:
    completer = ScriptedCompleter([reply("supports"), reply("contradicts")])
    reports, _ = calibrate(
        {
            "alpha": [pair("a", RelationshipType.SUPPORTS)],
            "beta": [pair("b", RelationshipType.CONTRADICTS)],
        },
        client=client_for(completer),
        budget=budget(),
    )
    assert set(reports) == {"alpha", "beta"}
    assert reports["alpha"].scored == 1
    assert reports["beta"].scored == 1


def test_budget_stop_keeps_finished_outcomes_and_marks_incomplete() -> None:
    completer = ScriptedCompleter([reply("supports"), reply("supports")])
    one_call = Budget(
        limits=Limits(
            max_tokens=1_000_000,
            max_cost_usd=Decimal("10"),
            max_calls=1,
            max_seconds=3600.0,
        )
    )
    outcomes, skipped, _, stopped = score(
        [pair("p1", RelationshipType.SUPPORTS), pair("p2", RelationshipType.SUPPORTS)],
        client=client_for(completer),
        budget=one_call,
    )
    assert stopped is True
    assert len(outcomes) == 1
    assert report("fixture", outcomes, skipped, complete=False).complete is False


def test_calibrate_does_not_run_datasets_after_a_budget_stop() -> None:
    completer = ScriptedCompleter([reply("supports"), reply("supports")])
    one_call = Budget(
        limits=Limits(
            max_tokens=1_000_000,
            max_cost_usd=Decimal("10"),
            max_calls=1,
            max_seconds=3600.0,
        )
    )
    reports, _ = calibrate(
        {
            "first": [
                pair("p1", RelationshipType.SUPPORTS),
                pair("p2", RelationshipType.SUPPORTS),
            ],
            "second": [pair("p3", RelationshipType.SUPPORTS)],
        },
        client=client_for(completer),
        budget=one_call,
    )
    assert list(reports) == ["first"]
    assert reports["first"].complete is False
    assert reports["first"].scored == 1


def test_perfect_verifier_has_a_degenerate_macro_f1_interval() -> None:
    outcomes = [
        Outcome("p1", RelationshipType.SUPPORTS, RelationshipType.SUPPORTS, False),
        Outcome(
            "p2", RelationshipType.CONTRADICTS, RelationshipType.CONTRADICTS, False
        ),
    ]
    result = report("fixture", outcomes, skipped_image_only=0)
    assert result.macro_f1_ci is not None
    assert result.macro_f1_ci.low == result.macro_f1_ci.high == pytest.approx(1.0)
