"""Visual candidates from figures, tables and charts already stored.

The multimodal worker reads only the images it is given. This module chooses them:
the stored visual evidence closest to the claim, each with its page or crop image.
Search and image lookup are passed in, so the rule is tested without a database.
"""

from collections.abc import Callable
from uuid import UUID

from substantiate.agents.interfaces import VisualCandidate
from substantiate.domain.claims import Claim
from substantiate.domain.enums import Modality
from substantiate.retrieval.filters import Filters
from substantiate.retrieval.interfaces import Hit

VISUAL_MODALITIES = frozenset({Modality.TABLE, Modality.FIGURE, Modality.CHART})

Search = Callable[[str, Filters, int], list[Hit]]
ImageOf = Callable[[UUID], bytes | None]


def stored_visual_candidates(
    *, search: Search, image_of: ImageOf, k: int = 2
) -> Callable[[Claim], tuple[VisualCandidate, ...]]:
    """Candidate source for `build_graph(visual_for=...)`.

    A hit with no image on disk is skipped, so the worker never reads a missing file.
    """
    if k < 1:
        raise ValueError("k must be at least 1")
    filters = Filters(modalities=VISUAL_MODALITIES)

    def for_claim(claim: Claim) -> tuple[VisualCandidate, ...]:
        found: list[VisualCandidate] = []
        for hit in search(claim.text, filters, k):
            image = image_of(hit.evidence_id)
            if image is not None:
                found.append(VisualCandidate(evidence_id=hit.evidence_id, image=image))
        return tuple(found)

    return for_claim
