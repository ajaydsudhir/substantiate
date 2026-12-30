"""Source tiers: how much a source can carry a claim, decided by its type.

Rules (deterministic, no model call):
1. The source type decides the tier (table below).
2. Origin is a fallback signal in one case only: a source of unknown type (OTHER)
   whose origin is a DOI or arXiv id is a scholarly record, so it is SECONDARY.
3. Otherwise an unknown type is UNRATED.

Tiers: PRIMARY is the original work or the owner's own statement; SECONDARY is a report
or analysis of others' work; TERTIARY is a summary, opinion or unattributed text.
The fixture in tests/domain/test_tier_fixture.py pins 30 cases.
"""

from pydantic import BaseModel, ConfigDict

from substantiate.domain.enums import SourceTier, SourceType
from substantiate.domain.independence import lineage_key


class TierDecision(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    tier: SourceTier
    rationale: str


# Tier meanings:
#   primary    the original work, or the owner's own statement about it
#   secondary  a report or analysis of someone else's work
#   tertiary   summaries, opinion or unattributed text
#   unrated    no basis to judge
_BY_TYPE: dict[SourceType, tuple[SourceTier, str]] = {
    SourceType.PEER_REVIEWED_PAPER: (
        SourceTier.PRIMARY,
        "peer-reviewed original research",
    ),
    SourceType.PREPRINT: (SourceTier.PRIMARY, "original research, not peer reviewed"),
    SourceType.OFFICIAL_DOCUMENTATION: (
        SourceTier.PRIMARY,
        "the owner's own documentation",
    ),
    SourceType.OFFICIAL_REPORT: (
        SourceTier.PRIMARY,
        "the owner's own report or filing",
    ),
    SourceType.CODE_REPOSITORY: (
        SourceTier.PRIMARY,
        "source code of the project itself",
    ),
    SourceType.NEWS_ARTICLE: (SourceTier.SECONDARY, "reports on other parties' work"),
    SourceType.BLOG_POST: (
        SourceTier.TERTIARY,
        "opinion or summary, author unverified",
    ),
    SourceType.WIKI_ARTICLE: (SourceTier.TERTIARY, "compiled summary of other sources"),
    SourceType.FORUM_POST: (SourceTier.TERTIARY, "user discussion, not checked"),
    SourceType.SOCIAL_POST: (SourceTier.TERTIARY, "short unverified post"),
    SourceType.OTHER: (SourceTier.UNRATED, "source type unknown"),
}

_SCHOLARLY_KEYS = ("doi:", "arxiv:")


def assign_tier(source_type: SourceType, origin: str) -> TierDecision:
    """Deterministic tier from the source type, with the origin as a fallback signal.

    The only use of origin: a source of unknown type whose origin is a DOI or
    arXiv id is a scholarly record, so it is rated secondary rather than unrated.
    """
    tier, reason = _BY_TYPE[source_type]
    if source_type is SourceType.OTHER and lineage_key(origin).startswith(
        _SCHOLARLY_KEYS
    ):
        return TierDecision(
            tier=SourceTier.SECONDARY,
            rationale="scholarly identifier, source type unclear",
        )
    return TierDecision(tier=tier, rationale=reason)
