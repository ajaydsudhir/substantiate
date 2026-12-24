from decimal import Decimal
from typing import Self

from pydantic import BaseModel, ConfigDict, Field


class BudgetExceeded(Exception):
    """A limit would be crossed.

    `budget` is the budget to keep. After `Budget.check` it is unchanged, because
    nothing was spent. After `Budget.charge` it already holds the usage that
    crossed the limit, so money spent on a call is never lost.
    """

    def __init__(
        self,
        dimension: str,
        spent: float | Decimal | int,
        limit: float | Decimal | int,
        *,
        budget: Budget | None = None,
    ):
        super().__init__(f"{dimension} budget exceeded: {spent} > {limit}")
        self.dimension = dimension
        self.budget = budget


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Limits(_Model):
    max_tokens: int = Field(gt=0)
    max_cost_usd: Decimal = Field(gt=0)
    max_calls: int = Field(gt=0)
    max_seconds: float = Field(gt=0)


class Usage(_Model):
    tokens: int = Field(default=0, ge=0)
    cost_usd: Decimal = Field(default=Decimal(0), ge=0)
    calls: int = Field(default=0, ge=0)
    seconds: float = Field(default=0, ge=0)

    def since(self, earlier: Usage) -> Usage:
        """The usage added between `earlier` and this total."""
        return Usage(
            tokens=self.tokens - earlier.tokens,
            cost_usd=self.cost_usd - earlier.cost_usd,
            calls=self.calls - earlier.calls,
            seconds=self.seconds - earlier.seconds,
        )

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            tokens=self.tokens + other.tokens,
            cost_usd=self.cost_usd + other.cost_usd,
            calls=self.calls + other.calls,
            seconds=self.seconds + other.seconds,
        )


class Budget(_Model):
    limits: Limits
    spent: Usage = Usage()

    def spend(self, usage: Usage) -> Self:
        """Return a new budget with usage added, without checking the limits."""
        return self.model_copy(update={"spent": self.spent + usage})

    def _breach(
        self,
    ) -> tuple[str, float | Decimal | int, float | Decimal | int] | None:
        total = self.spent
        checks = (
            ("tokens", total.tokens, self.limits.max_tokens),
            ("cost_usd", total.cost_usd, self.limits.max_cost_usd),
            ("calls", total.calls, self.limits.max_calls),
            ("seconds", total.seconds, self.limits.max_seconds),
        )
        for dimension, spent, limit in checks:
            if spent > limit:
                return dimension, spent, limit
        return None

    def check(self, usage: Usage) -> None:
        """Raise if usage would cross a limit. Records nothing: use before a call."""
        after = self.spend(usage)
        if (breach := after._breach()) is not None:
            raise BudgetExceeded(*breach, budget=self)

    def reserve(self, usage: Usage) -> Self:
        """Count an action before doing it, such as one fetch or one search.

        A refused reservation records nothing, so the budget never counts an action
        that did not start. Use `charge` for money that was spent.
        """
        self.check(usage)
        return self.spend(usage)

    def charge(self, usage: Usage) -> Self:
        """Return a new budget with usage added. Raise if a limit is crossed.

        The error carries the budget with the usage recorded, so the caller can
        keep the spending of a call that went over.
        """
        after = self.spend(usage)
        if (breach := after._breach()) is not None:
            raise BudgetExceeded(*breach, budget=after)
        return after


def day_has_room(
    *,
    spent_usd: Decimal,
    open_runs: int,
    run_cap_usd: Decimal,
    daily_cap_usd: Decimal,
) -> bool:
    """True when one more run can start without the day's commitments passing the cap.

    A finished run commits what it spent. A run that is still open, or that failed
    without a record of its spending, commits its whole per-run cap. The new run must
    fit with its own cap reserved.
    """
    if run_cap_usd <= 0 or daily_cap_usd <= 0:
        raise ValueError("caps must be positive")
    committed = spent_usd + run_cap_usd * open_runs
    return committed + run_cap_usd <= daily_cap_usd
