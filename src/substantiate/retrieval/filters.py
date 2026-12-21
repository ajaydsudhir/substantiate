"""Metadata filters for stored evidence: publication date, source type and modality.

An empty set means "no restriction" for that field. A date filter excludes
evidence whose source has no publication date, because it cannot be shown to
fall inside the range.
"""

from dataclasses import dataclass, field
from datetime import date

from substantiate.domain.enums import Modality, SourceType


@dataclass(frozen=True)
class Filters:
    published_from: date | None = None
    published_to: date | None = None
    source_types: frozenset[SourceType] = field(default_factory=frozenset)
    modalities: frozenset[Modality] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if (
            self.published_from is not None
            and self.published_to is not None
            and self.published_from > self.published_to
        ):
            raise ValueError("published_from is after published_to")

    def matches(
        self,
        *,
        source_type: SourceType,
        published_on: date | None,
        modality: Modality,
    ) -> bool:
        if self.source_types and source_type not in self.source_types:
            return False
        if self.modalities and modality not in self.modalities:
            return False
        if self.published_from is None and self.published_to is None:
            return True
        if published_on is None:
            return False
        if self.published_from is not None and published_on < self.published_from:
            return False
        return self.published_to is None or published_on <= self.published_to
