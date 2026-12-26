"""Common shape of every benchmark item, whatever the source dataset.

Adapters (plan commits 72 to 74 and later) convert each dataset into these
types. Metrics and runners read only these types, never a raw dataset format.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Protocol

from substantiate.domain.enums import Modality


@dataclass(frozen=True)
class GoldEvidence:
    """One piece of evidence that a correct answer must rest on.

    `locator` names the place in the source (page, paragraph, table cell).
    `bbox` is (x0, y0, x1, y1) on the page image, when the dataset gives one.
    `modality` is how the evidence is shown: text, table, figure or chart.
    """

    source_id: str
    locator: str | None = None
    text: str | None = None
    bbox: tuple[float, float, float, float] | None = None
    modality: Modality = Modality.TEXT

    def __post_init__(self) -> None:
        if not self.source_id:
            raise ValueError("source_id must not be empty")
        if self.bbox is not None:
            x0, y0, x1, y1 = self.bbox
            if x1 < x0 or y1 < y0:
                raise ValueError(
                    f"bbox must have x1 >= x0 and y1 >= y0, got {self.bbox}"
                )


@dataclass(frozen=True)
class Question:
    id: str
    dataset: str
    text: str
    gold_evidence: tuple[GoldEvidence, ...] = ()
    gold_answer: str | None = None
    answer_date: str | None = None  # ISO date, for temporal questions
    metadata: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("question id must not be empty")
        if not self.text.strip():
            raise ValueError(f"question {self.id} has no text")


class DatasetAdapter(Protocol):
    """Loads one dataset split as Question items. Loading must not call any model."""

    name: str

    def load(self, split: str) -> Iterable[Question]: ...
