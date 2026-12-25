from uuid import uuid4

from substantiate.agents.visual_sources import (
    VISUAL_MODALITIES,
    stored_visual_candidates,
)
from substantiate.domain.claims import Claim, RequiredEvidence
from substantiate.domain.enums import Modality
from substantiate.retrieval.filters import Filters
from substantiate.retrieval.interfaces import Hit

CLAIM = Claim(
    id=uuid4(),
    investigation_id=uuid4(),
    text="Tool X context window is 8k tokens.",
    claim_type="numeric",
    required_evidence=RequiredEvidence(modalities=frozenset({Modality.TEXT})),
)


def _hit(evidence_id) -> Hit:
    return Hit(evidence_id=evidence_id, content="", score=0.5)


def test_candidates_come_from_visual_search_with_their_image_bytes() -> None:
    first, second = uuid4(), uuid4()
    seen: list[tuple[str, Filters, int]] = []

    def search(query, filters, k):
        seen.append((query, filters, k))
        return [_hit(first), _hit(second)]

    images = {first: b"\x89PNG one", second: b"\x89PNG two"}
    for_claim = stored_visual_candidates(search=search, image_of=images.get, k=2)

    candidates = for_claim(CLAIM)

    assert [c.evidence_id for c in candidates] == [first, second]
    assert candidates[0].image == b"\x89PNG one"
    query, filters, k = seen[0]
    assert query == CLAIM.text
    assert filters.modalities == VISUAL_MODALITIES
    assert k == 2


def test_a_hit_without_an_image_on_disk_is_skipped() -> None:
    with_image, without = uuid4(), uuid4()
    for_claim = stored_visual_candidates(
        search=lambda q, f, k: [_hit(without), _hit(with_image)],
        image_of={with_image: b"\x89PNG"}.get,
    )

    assert [c.evidence_id for c in for_claim(CLAIM)] == [with_image]


def test_no_visual_evidence_gives_no_candidates() -> None:
    for_claim = stored_visual_candidates(
        search=lambda q, f, k: [], image_of=lambda i: None
    )

    assert for_claim(CLAIM) == ()


def test_k_below_one_is_refused() -> None:
    try:
        stored_visual_candidates(
            search=lambda q, f, k: [], image_of=lambda i: None, k=0
        )
    except ValueError:
        return
    raise AssertionError("k=0 must be refused")
