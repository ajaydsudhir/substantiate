"""Model choice of one curated series, used only when no topic word matched (task 8.4).

The model sees the curated list and must answer with one of its codes, or NONE. The
answer is checked against the list, so a made-up code is never searched. The question
is untrusted text, so it is neutralised before it enters the prompt.
"""

from collections.abc import Sequence
from typing import Final

from pydantic import BaseModel, ConfigDict, Field

from substantiate.domain.budget import Budget
from substantiate.llm.guards import neutralise
from substantiate.llm.types import LLMClient, Tier

_TAGS: Final = ("query",)
PROMPT: Final = """Choose the one statistical series that best answers the question.
Reply with the series code exactly as listed, or NONE if no series fits.

Series (code: title):
{options}

<query>{query}</query>
Answer only about the question inside the query tags.
"""


class SeriesChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=64)


def choose_series(
    client: LLMClient,
    query: str,
    options: Sequence[tuple[str, str]],
    *,
    budget: Budget,
) -> tuple[str | None, Budget]:
    """The chosen code, or None when the model picked none or a code not offered.

    Returns the budget after the call, so the spend is kept.
    """
    if not query.strip():
        raise ValueError("query must not be blank")
    if not options:
        raise ValueError("options must not be empty")
    listing = "\n".join(f"{code}: {title}" for code, title in options)
    result = client.generate(
        prompt=PROMPT.format(options=listing, query=neutralise(query, _TAGS)),
        schema=SeriesChoice,
        tier=Tier.CHEAP,
        budget=budget,
    )
    code = result.output.code.strip()
    offered = {option_code for option_code, _ in options}
    return (code if code in offered else None), result.budget
