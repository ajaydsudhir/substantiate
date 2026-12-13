from datetime import date
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from substantiate.domain.claims import TemporalScope


class TemporalStatus(StrEnum):
    WITHIN_SCOPE = "within_scope"
    OUTSIDE_SCOPE = "outside_scope"
    OUTDATED = "outdated"
    UNDATED = "undated"


class TemporalAssessment(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: TemporalStatus
    age_days: int | None
    reason: str

    @property
    def age_disclosed(self) -> bool:
        """True when the evidence date is known, so its age can be shown."""
        return self.age_days is not None


def assess_temporal(
    scope: TemporalScope,
    published_on: date | None,
    today: date,
    max_age_days: int | None = None,
) -> TemporalAssessment:
    """Compare evidence date with the claim's period and, optionally, a maximum age.

    Order of checks: undated, then outside the period, then too old, else within.
    `max_age_days` applies only to evidence inside the period. A claim about the
    present passes None; a claim about a fixed period usually does not need it.
    """
    if published_on is None:
        return TemporalAssessment(
            status=TemporalStatus.UNDATED,
            age_days=None,
            reason="no publication date",
        )

    age = (today - published_on).days
    if scope.start is not None and published_on < scope.start:
        return TemporalAssessment(
            status=TemporalStatus.OUTSIDE_SCOPE,
            age_days=age,
            reason="published before the period the claim covers",
        )
    if scope.end is not None and published_on > scope.end:
        return TemporalAssessment(
            status=TemporalStatus.OUTSIDE_SCOPE,
            age_days=age,
            reason="published after the period the claim covers",
        )
    if max_age_days is not None and age > max_age_days:
        return TemporalAssessment(
            status=TemporalStatus.OUTDATED,
            age_days=age,
            reason=f"{age} days old, limit is {max_age_days}",
        )
    return TemporalAssessment(
        status=TemporalStatus.WITHIN_SCOPE,
        age_days=age,
        reason="within the period and age limit",
    )
