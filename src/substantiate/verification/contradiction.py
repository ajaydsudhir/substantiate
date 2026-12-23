"""Contradiction detection: supporting and contradicting evidence, by independent work.

Pure rule, no model. Counting is by lineage (domain commit 47), so a mirror, a
preprint and its paper, or two copies of one page count as one work. A claim is
contested when at least one independent work supports it and at least one
independent work contradicts it. Neutral relationships are not counted.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from substantiate.domain.enums import RelationshipType
from substantiate.domain.independence import lineage_key

_SUPPORTING = frozenset(
    {RelationshipType.SUPPORTS, RelationshipType.PARTIALLY_SUPPORTS}
)


@dataclass(frozen=True)
class Stance:
    """One verified relationship, with the origin of the source it came from."""

    origin: str
    relationship: RelationshipType


@dataclass(frozen=True)
class ContradictionReport:
    supporting_works: frozenset[str]
    contradicting_works: frozenset[str]

    @property
    def contested(self) -> bool:
        return bool(self.supporting_works) and bool(self.contradicting_works)


def detect(
    stances: Iterable[Stance], aliases: Mapping[str, str] | None = None
) -> ContradictionReport:
    """Group the stances by work and report which works support or contradict.

    If one work both supports and contradicts a claim, it appears on both sides
    and the claim is contested. That is a real disagreement inside one source,
    so it is reported, not resolved here.
    """
    supporting: set[str] = set()
    contradicting: set[str] = set()
    for stance in stances:
        key = lineage_key(stance.origin, aliases)
        if stance.relationship in _SUPPORTING:
            supporting.add(key)
        elif stance.relationship is RelationshipType.CONTRADICTS:
            contradicting.add(key)
    return ContradictionReport(
        supporting_works=frozenset(supporting),
        contradicting_works=frozenset(contradicting),
    )
