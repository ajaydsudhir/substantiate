"""Regression thresholds for agent changes, loaded from data (not code).

`evaluation/thresholds.json` is tracked so CI can read it. Each metric has a
direction: `max` means the value must not exceed the limit, `min` means it must
not fall below it. A `null` limit is unset: the check reports UNSET, never PASS.
R3 fills the limits from the full ablation run (see the README benchmark section).

    uv run python -m substantiate.evaluation.thresholds check metrics.json \
        [thresholds.json]

Exit 1 on FAIL or MISSING. UNSET passes and is printed: the gate checks nothing for
that metric until its limit is set.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final

DEFAULT_PATH: Final = Path(__file__).with_name("thresholds.json")
DIRECTIONS: Final = frozenset({"max", "min"})


class Outcome(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    UNSET = "unset"
    MISSING = "missing"


@dataclass(frozen=True)
class Threshold:
    metric: str
    direction: str
    limit: float | None

    def __post_init__(self) -> None:
        if not self.metric:
            raise ValueError("a threshold needs a metric name")
        if self.direction not in DIRECTIONS:
            raise ValueError(f"{self.metric}: direction must be max or min")
        if self.limit is not None and not isinstance(self.limit, int | float):
            raise ValueError(f"{self.metric}: limit must be a number or null")

    def check(self, value: float | None) -> Outcome:
        if value is None:
            return Outcome.MISSING
        if self.limit is None:
            return Outcome.UNSET
        if self.direction == "max":
            return Outcome.PASS if value <= self.limit else Outcome.FAIL
        return Outcome.PASS if value >= self.limit else Outcome.FAIL


def load(path: Path = DEFAULT_PATH) -> dict[str, Threshold]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("version") != 1:
        raise ValueError(f"{path}: unsupported thresholds version")
    thresholds = {
        name: Threshold(name, spec["direction"], spec["limit"])
        for name, spec in data["metrics"].items()
    }
    return thresholds


def check(
    values: Mapping[str, float | None], thresholds: Mapping[str, Threshold]
) -> dict[str, Outcome]:
    """Outcome per threshold. A metric absent from `values` is MISSING, not PASS."""
    return {name: t.check(values.get(name)) for name, t in thresholds.items()}


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3) or argv[0] != "check":
        print(
            "usage: python -m substantiate.evaluation.thresholds check METRICS.json "
            "[THRESHOLDS.json]"
        )
        return 2
    values = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    path = Path(argv[2]) if len(argv) == 3 else DEFAULT_PATH
    results = check(values, load(path))
    for name, outcome in results.items():
        print(f"{outcome.value:8} {name}")
    failed = [n for n, o in results.items() if o in (Outcome.FAIL, Outcome.MISSING)]
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
