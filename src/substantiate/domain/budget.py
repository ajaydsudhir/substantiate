from decimal import Decimal
from typing import Self

from pydantic import BaseModel, ConfigDict, Field


class BudgetExceeded(Exception):
    """Raised before a charge that would cross a limit. The budget is left unchanged."""

    def __init__(
        self, dimension: str, spent: float | Decimal | int, limit: float | Decimal | int
    ):
        super().__init__(f"{dimension} budget exceeded: {spent} > {limit}")
        self.dimension = dimension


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

    def charge(self, usage: Usage) -> Self:
        """Return a new budget with usage added. Raise if a limit would be crossed."""
        total = self.spent + usage
        checks = (
            ("tokens", total.tokens, self.limits.max_tokens),
            ("cost_usd", total.cost_usd, self.limits.max_cost_usd),
            ("calls", total.calls, self.limits.max_calls),
            ("seconds", total.seconds, self.limits.max_seconds),
        )
        for dimension, spent, limit in checks:
            if spent > limit:
                raise BudgetExceeded(dimension, spent, limit)
        return self.model_copy(update={"spent": total})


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
