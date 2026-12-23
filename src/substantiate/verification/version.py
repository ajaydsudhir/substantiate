"""Date and version check for evidence used against a claim.

Pure rules, no model. A claim about a specific software release or paper version
can be contradicted by evidence about another version, even when the evidence
supports the claim's wording. The check reports this without judging the text.
"""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from substantiate.domain.claims import TemporalScope
from substantiate.domain.evidence import Source
from substantiate.domain.temporal import (
    TemporalAssessment,
    TemporalStatus,
    assess_temporal,
)


class VersionStatus(StrEnum):
    MATCHES = "matches"
    DIFFERENT = "different"
    UNKNOWN = "unknown"  # the claim or the source names no version


@dataclass(frozen=True)
class DateVersionCheck:
    temporal: TemporalAssessment
    version: VersionStatus

    @property
    def usable(self) -> bool:
        """False when the evidence is about another version or outside the period."""
        if self.version is VersionStatus.DIFFERENT:
            return False
        return self.temporal.status not in (
            TemporalStatus.OUTSIDE_SCOPE,
            TemporalStatus.OUTDATED,
        )


def normalise_version(version: str) -> str:
    """Compare versions without case, spaces, or a leading 'v' or 'version'.

    'v2.1', 'Version 2.1' and ' 2.1 ' are the same version. The rule does not
    order versions: '2.10' and '2.9' are simply different.
    """
    text = version.strip().lower()
    text = text.removeprefix("version").strip()
    return text.removeprefix("v").strip()


def version_status(
    claim_version: str | None, source_version: str | None
) -> VersionStatus:
    if not claim_version or not source_version:
        return VersionStatus.UNKNOWN
    if normalise_version(claim_version) == normalise_version(source_version):
        return VersionStatus.MATCHES
    return VersionStatus.DIFFERENT


def check_date_and_version(
    scope: TemporalScope,
    source: Source,
    claim_version: str | None,
    today: date,
    max_age_days: int | None = None,
) -> DateVersionCheck:
    temporal = assess_temporal(scope, source.published_on, today, max_age_days)
    return DateVersionCheck(
        temporal=temporal,
        version=version_status(claim_version, source.version),
    )
