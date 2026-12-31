"""Domain gap-set validator (task 12.2). Fixtures only: no model, no network."""

from typing import Any

from substantiate.evaluation.gapset import TARGET_PER_DOMAIN, check_domain_set

SNAPSHOT = {
    "https://example.org/a": "Revenue was 4.2 million in Q3.",
    "https://example.org/b": "Staff at the clinic rose to 40.",
}


def _row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": "fin-01",
        "domain": "finance",
        "answer_status": "strong",
        "required_independent_sources": 1,
        "gold_evidence": [
            {
                "source_id": "https://example.org/a",
                "text": "Revenue was 4.2 million",
                "lineage": "a",
            }
        ],
    }
    row.update(overrides)
    return row


def test_a_valid_item_has_no_problems() -> None:
    report = check_domain_set([_row()], SNAPSHOT)

    assert report.problems == []
    assert report.counts == {"finance": 1}


def test_a_missing_domain_is_reported_with_the_item_id() -> None:
    row = _row()
    del row["domain"]

    report = check_domain_set([row], SNAPSHOT)

    assert any("fin-01" in p and "domain" in p for p in report.problems)


def test_an_unknown_domain_is_reported() -> None:
    report = check_domain_set([_row(domain="astrology")], SNAPSHOT)

    assert any("astrology" in p for p in report.problems)


def test_an_invalid_answer_status_is_reported() -> None:
    report = check_domain_set([_row(answer_status="probably")], SNAPSHOT)

    assert any("probably" in p for p in report.problems)


def test_a_quote_missing_from_its_snapshot_is_reported() -> None:
    row = _row(
        gold_evidence=[
            {
                "source_id": "https://example.org/a",
                "text": "Revenue was 4.3 million",
                "lineage": "a",
            }
        ]
    )

    report = check_domain_set([row], SNAPSHOT)

    assert any("not found" in p and "fin-01" in p for p in report.problems)


def test_whitespace_differences_do_not_reject_a_true_quote() -> None:
    row = _row(
        gold_evidence=[
            {
                "source_id": "https://example.org/a",
                "text": "Revenue  was\n4.2 million",
                "lineage": "a",
            }
        ]
    )

    assert check_domain_set([row], SNAPSHOT).problems == []


def test_fewer_independent_lineages_than_required_is_reported() -> None:
    row = _row(required_independent_sources=2)

    report = check_domain_set([row], SNAPSHOT)

    assert any("lineage" in p and "fin-01" in p for p in report.problems)


def test_domains_below_the_target_are_listed() -> None:
    report = check_domain_set([_row()], SNAPSHOT)

    assert report.short == {"finance": 1}
    assert TARGET_PER_DOMAIN == 10
