"""Tier lookup for extraction: known sources keep their tier; unknown stay primary."""

from uuid import uuid4

from substantiate.domain.enums import Modality, SourceTier, SourceType
from substantiate.orchestration.extraction import source_lookup
from substantiate.orchestration.state import InvestigationState, SourceFacts


def test_known_sources_get_their_tier_and_unknown_ones_count_as_primary() -> None:
    blog_id, unknown_id = uuid4(), uuid4()
    state = InvestigationState(
        sources={
            blog_id: SourceFacts(
                origin="https://blog.example.com/p",
                source_type=SourceType.BLOG_POST,
                modality=Modality.TEXT,
                published_on=None,
            )
        }
    )

    source_of = source_lookup(state)

    assert source_of(blog_id) == ("https://blog.example.com/p", SourceTier.TERTIARY)
    assert source_of(unknown_id) == (f"unknown:{unknown_id}", SourceTier.PRIMARY)
