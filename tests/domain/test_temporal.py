from datetime import date

import pytest

from substantiate.domain.claims import TemporalScope
from substantiate.domain.temporal import TemporalStatus, assess_temporal

TODAY = date(2026, 12, 13)
OPEN = TemporalScope()
PERIOD_2024 = TemporalScope(start=date(2024, 1, 1), end=date(2024, 12, 31))


@pytest.mark.parametrize(
    ("scope", "published", "max_age", "expected"),
    [
        # undated evidence cannot be placed, whatever the scope
        (OPEN, None, None, TemporalStatus.UNDATED),
        (PERIOD_2024, None, 30, TemporalStatus.UNDATED),
        # inside an open scope, no age limit
        (OPEN, date(2010, 1, 1), None, TemporalStatus.WITHIN_SCOPE),
        # inside a closed period
        (PERIOD_2024, date(2024, 6, 1), None, TemporalStatus.WITHIN_SCOPE),
        (PERIOD_2024, date(2024, 1, 1), None, TemporalStatus.WITHIN_SCOPE),
        (PERIOD_2024, date(2024, 12, 31), None, TemporalStatus.WITHIN_SCOPE),
        # outside the period, on either side
        (PERIOD_2024, date(2023, 12, 31), None, TemporalStatus.OUTSIDE_SCOPE),
        (PERIOD_2024, date(2025, 1, 1), None, TemporalStatus.OUTSIDE_SCOPE),
        # too old for a current claim
        (OPEN, date(2025, 1, 1), 365, TemporalStatus.OUTDATED),
        (OPEN, date(2026, 11, 1), 365, TemporalStatus.WITHIN_SCOPE),
        # a closed period is checked before age
        (PERIOD_2024, date(2024, 6, 1), 30, TemporalStatus.OUTDATED),
    ],
)
def test_temporal_status_table(
    scope: TemporalScope,
    published: date | None,
    max_age: int | None,
    expected: TemporalStatus,
) -> None:
    assessment = assess_temporal(scope, published, TODAY, max_age_days=max_age)

    assert assessment.status is expected


def test_age_in_days_is_disclosed_when_date_known() -> None:
    assessment = assess_temporal(OPEN, date(2026, 12, 3), TODAY)

    assert assessment.age_days == 10
    assert assessment.age_disclosed


def test_age_is_not_disclosed_when_undated() -> None:
    assessment = assess_temporal(OPEN, None, TODAY)

    assert assessment.age_days is None
    assert not assessment.age_disclosed


def test_outdated_evidence_still_discloses_its_age() -> None:
    assessment = assess_temporal(OPEN, date(2020, 1, 1), TODAY, max_age_days=365)

    assert assessment.status is TemporalStatus.OUTDATED
    assert assessment.age_disclosed
