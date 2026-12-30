"""Answer composition: the status rule sets the wording; the model writes the body.

The status statement and the gap list are fixed text, so the model cannot soften
an uncertain answer into a confident one. The body is drafted from the supported
claims only (strong tier, architecture section 7), and each drafted sentence names
the claims it states. The orchestration node drops any sentence that names a claim
it cannot cite. Under status `none` no body is shown at all, because nothing was
verified.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from substantiate.domain.enums import AnswerStatus

PROMPT_VERSION: Final = "answer-v2"
STATEMENTS: Final[dict[AnswerStatus, str]] = {
    AnswerStatus.STRONG: "Verified: every claim is supported by primary evidence.",
    AnswerStatus.LIMITED: "Partly verified: some claims are not fully supported.",
    AnswerStatus.CONTRADICTORY: (
        "Sources disagree on at least one claim. Only supporting sources are cited."
    ),
    AnswerStatus.OUTDATED: (
        "Outdated: the evidence is older than the period the claim covers."
    ),
    AnswerStatus.UNRELIABLE: (
        "Low confidence: the supporting sources are tertiary or unrated."
    ),
    AnswerStatus.INSUFFICIENT: (
        "Insufficient: the evidence does not settle at least one claim."
    ),
    AnswerStatus.NONE: "No verified answer: no claim could be supported by evidence.",
}


@dataclass(frozen=True)
class SupportedClaim:
    """A claim with verified support, and the text of the evidence that supports it."""

    text: str
    excerpts: tuple[str, ...]


def claim_label(index: int) -> str:
    """The label a claim carries in the drafting prompt, from its position (0-based)."""
    return f"C{index + 1}"


def compose(
    status: AnswerStatus,
    body: str | None,
    gaps: Sequence[str],
    notes: Sequence[str] = (),
    disputes: Sequence[str] = (),
) -> str:
    """Status statement first, then the body (not for `none`), then disputes by sources
    of lower tier, then reviewer notes, then the gaps. Notes say what a person
    confirmed; disputes and notes never change the status."""
    parts = [STATEMENTS[status]]
    if status is not AnswerStatus.NONE and body:
        parts.append(body.strip())
    if disputes:
        parts.append(
            "Disputed by a source of lower tier:\n"
            + "\n".join(f"- {d}" for d in disputes)
        )
    if notes:
        parts.append("Reviewer confirmed:\n" + "\n".join(f"- {note}" for note in notes))
    if gaps:
        parts.append("Gaps:\n" + "\n".join(f"- {gap}" for gap in gaps))
    return "\n\n".join(parts)
