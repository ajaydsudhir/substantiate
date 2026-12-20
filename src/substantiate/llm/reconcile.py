"""Compare logged model cost with the provider dashboard total.

Usage (the log is the JSON output of the app, saved to a file):

    uv run python -m substantiate.llm.reconcile --logs llm.jsonl \
        --start 2026-12-01 --end 2026-12-20 --dashboard-usd 1.2345

Prints the logged total, the dashboard total, the difference and the relative
difference. Exits with status 2 when the relative difference exceeds
--tolerance. A mismatch is a bug in cost accounting (plan section 10).
"""

import argparse
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path


@dataclass(frozen=True)
class Reconciliation:
    logged_usd: Decimal
    dashboard_usd: Decimal

    @property
    def difference_usd(self) -> Decimal:
        return self.logged_usd - self.dashboard_usd

    @property
    def relative(self) -> Decimal:
        if self.dashboard_usd == 0:
            return Decimal(0) if self.logged_usd == 0 else Decimal("Infinity")
        return abs(self.difference_usd) / self.dashboard_usd


def sum_logged_cost(path: Path, *, start: date, end: date) -> Decimal:
    """Sum cost_usd of llm_attempt events whose UTC date is in [start, end]."""
    total = Decimal(0)
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        if record.get("event") != "llm_attempt":
            continue
        day = date.fromisoformat(record["timestamp"][:10])
        if start <= day <= end:
            total += Decimal(record["cost_usd"])
    return total


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--logs", type=Path, required=True)
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    parser.add_argument("--dashboard-usd", type=Decimal, required=True)
    parser.add_argument("--tolerance", type=Decimal, default=Decimal("0.05"))
    args = parser.parse_args(argv)

    logged = sum_logged_cost(args.logs, start=args.start, end=args.end)
    result = Reconciliation(logged_usd=logged, dashboard_usd=args.dashboard_usd)
    print(f"logged usd:    {result.logged_usd:.6f}")
    print(f"dashboard usd: {result.dashboard_usd:.6f}")
    print(f"difference:    {result.difference_usd:+.6f}")
    print(f"relative:      {result.relative:.2%} (tolerance {args.tolerance:.2%})")
    if result.relative > args.tolerance:
        print("MISMATCH: check cost accounting before trusting the totals")
        return 2
    print("OK: within tolerance")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
