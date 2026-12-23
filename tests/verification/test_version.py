from datetime import date
from uuid import UUID

import pytest

from substantiate.domain.claims import TemporalScope
from substantiate.domain.enums import SourceType
from substantiate.domain.evidence import Source
from substantiate.domain.temporal import TemporalStatus
from substantiate.verification.version import (
    VersionStatus,
    check_date_and_version,
    normalise_version,
    version_status,
)

TODAY = date(2026, 12, 22)


def source(published: date | None, version: str | None) -> Source:
    return Source(
        id=UUID("00000000-0000-4000-8000-000000000006"),
        source_type=SourceType.CODE_REPOSITORY,
        origin="https://github.com/example/tool",
        published_on=published,
        version=version,
    )


@pytest.mark.parametrize(
    ("raw", "normal"),
    [
        ("2.1", "2.1"),
        ("v2.1", "2.1"),
        ("Version 2.1", "2.1"),
        (" V2.1 ", "2.1"),
        ("2.10", "2.10"),
    ],
)
def test_normalise_version(raw: str, normal: str) -> None:
    assert normalise_version(raw) == normal


@pytest.mark.parametrize(
    ("claim", "source_version", "expected"),
    [
        ("v2.1", "2.1", VersionStatus.MATCHES),
        ("2.1", "2.2", VersionStatus.DIFFERENT),
        ("2.10", "2.9", VersionStatus.DIFFERENT),
        (None, "2.1", VersionStatus.UNKNOWN),
        ("2.1", None, VersionStatus.UNKNOWN),
        ("", "2.1", VersionStatus.UNKNOWN),
    ],
)
def test_version_status(
    claim: str | None, source_version: str | None, expected: VersionStatus
) -> None:
    assert version_status(claim, source_version) is expected


@pytest.mark.parametrize(
    ("published", "scope", "claim_version", "source_version", "usable"),
    [
        # Current evidence, matching version: usable.
        (date(2026, 11, 1), TemporalScope(), "2.1", "2.1", True),
        # Undated evidence is not known to be outdated: usable, status undated.
        (None, TemporalScope(), None, None, True),
        # Right version but published before the claim's period: not usable.
        (
            date(2019, 1, 1),
            TemporalScope(start=date(2024, 1, 1)),
            None,
            None,
            False,
        ),
        # Published after the claim's period: not usable.
        (
            date(2026, 1, 1),
            TemporalScope(end=date(2025, 12, 31)),
            None,
            None,
            False,
        ),
        # Within the period but about another version: not usable.
        (
            date(2026, 1, 1),
            TemporalScope(),
            "3.0",
            "2.9",
            False,
        ),
    ],
)
def test_usable_combines_date_and_version(
    published: date | None,
    scope: TemporalScope,
    claim_version: str | None,
    source_version: str | None,
    usable: bool,
) -> None:
    check = check_date_and_version(
        scope, source(published, source_version), claim_version, TODAY
    )
    assert check.usable is usable


def test_date_status_is_reported_alongside_version() -> None:
    check = check_date_and_version(
        TemporalScope(),
        source(None, "2.1"),
        "2.1",
        TODAY,
    )
    assert check.temporal.status is TemporalStatus.UNDATED
    assert check.version is VersionStatus.MATCHES
