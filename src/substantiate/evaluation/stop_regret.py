"""Stop regret: how much quality a stopped run gives up compared with a longer run.

For each question, regret = score(longer run) - score(stopped run). Positive means
the stopped run did worse. Scores come from the answer scorer; this module only pairs
them by question id, so both runs must cover the same questions.
"""

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class StopRegret:
    per_question: dict[str, float]
    mean: float
    stopped_worse_share: float  # share of questions with regret > 0


def stop_regret(
    stopped: Mapping[str, float], longer: Mapping[str, float]
) -> StopRegret:
    shared = sorted(set(stopped) & set(longer))
    if not shared:
        raise ValueError("the two runs share no question ids")
    per_question = {qid: longer[qid] - stopped[qid] for qid in shared}
    values = list(per_question.values())
    return StopRegret(
        per_question=per_question,
        mean=sum(values) / len(values),
        stopped_worse_share=sum(v > 0 for v in values) / len(values),
    )
