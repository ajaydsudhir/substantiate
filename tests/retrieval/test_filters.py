from datetime import date

import pytest

from substantiate.domain.enums import Modality, SourceType
from substantiate.retrieval.filters import Filters

PAPER = SourceType.PEER_REVIEWED_PAPER
OLD = date(2019, 6, 1)
MID = date(2022, 6, 1)
NEW = date(2025, 6, 1)


@pytest.mark.parametrize(
    ("filters", "source_type", "published_on", "modality", "expected"),
    [
        (Filters(), PAPER, None, Modality.TEXT, True),
        (Filters(), PAPER, OLD, Modality.TABLE, True),
        (Filters(published_from=MID), PAPER, NEW, Modality.TEXT, True),
        (Filters(published_from=MID), PAPER, OLD, Modality.TEXT, False),
        (Filters(published_to=MID), PAPER, NEW, Modality.TEXT, False),
        (Filters(published_to=MID), PAPER, MID, Modality.TEXT, True),
        (
            Filters(published_from=MID, published_to=MID),
            PAPER,
            MID,
            Modality.TEXT,
            True,
        ),
        # No date on the source cannot be shown to be in range.
        (Filters(published_from=MID), PAPER, None, Modality.TEXT, False),
        (Filters(published_to=MID), PAPER, None, Modality.TEXT, False),
        (
            Filters(source_types=frozenset({SourceType.PREPRINT})),
            PAPER,
            MID,
            Modality.TEXT,
            False,
        ),
        (
            Filters(source_types=frozenset({PAPER})),
            PAPER,
            None,
            Modality.TEXT,
            True,
        ),
        (
            Filters(modalities=frozenset({Modality.TABLE, Modality.CHART})),
            PAPER,
            MID,
            Modality.TEXT,
            False,
        ),
        (
            Filters(modalities=frozenset({Modality.TABLE})),
            PAPER,
            MID,
            Modality.TABLE,
            True,
        ),
    ],
)
def test_matches_table(
    filters: Filters,
    source_type: SourceType,
    published_on: date | None,
    modality: Modality,
    expected: bool,
) -> None:
    assert (
        filters.matches(
            source_type=source_type, published_on=published_on, modality=modality
        )
        is expected
    )


def test_inverted_date_range_is_rejected() -> None:
    with pytest.raises(ValueError, match="published_from is after published_to"):
        Filters(published_from=NEW, published_to=OLD)
