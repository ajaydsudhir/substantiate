"""Ablation configurations: the full system with one part removed (plan commit 204).

Each configuration changes the graph in one way, so a difference from FULL is
caused by that part alone:

- without a worker: the worker is not in the graph and receives no claims. Without
  the web worker, refresh and contradiction investigation are also left out,
  because both search the web.
- without the verifier: retrieved evidence is counted as support, with method
  RULE and no model verdict (orchestration.work.accept_node).
- without the sufficiency rule: one round of search, then the answer. No refresh
  and no contradiction investigation.
- without the contradiction node: the B5 wiring (investigate_contradictions=False).
- without the scout: every text route is off; the visual reader still runs.

Roles not removable: the Writer (it drafts the answer) and the citation check
(deterministic, always on). The orchestrator is the graph itself.

Names are the labels used in results files and in the report.
"""

from dataclasses import dataclass

from substantiate.agents.scout import TEXT_ROUTES
from substantiate.orchestration.dispatch import VISUAL_ROUTE

# Ablation names are the Scout routes and the visual worker (see agents.scout).
ALL_WORKERS = frozenset({*TEXT_ROUTES, VISUAL_ROUTE})


@dataclass(frozen=True)
class Ablation:
    name: str
    workers: frozenset[str] = ALL_WORKERS
    verifier: bool = True
    sufficiency: bool = True
    contradiction: bool = True

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("an ablation needs a name")
        if not self.workers:
            raise ValueError(f"{self.name}: at least one worker must stay enabled")
        unknown = self.workers - ALL_WORKERS
        if unknown:
            raise ValueError(f"{self.name}: unknown workers {sorted(unknown)}")


FULL = Ablation("full")
# A follow-up that searches only the scholarly worker (the GitHub-only search).
# Not an evaluation configuration, so it is not in CONFIGURATIONS.
GITHUB_FOLLOW_UP = Ablation("github-follow-up", workers=frozenset({"scholarly"}))
# Low-cost mode (a per-question choice in the API): the text workers only, so no
# vision worker runs. Not an evaluation configuration, so it is not in CONFIGURATIONS.
LOW_COST = Ablation("low-cost", workers=frozenset(TEXT_ROUTES))

CONFIGURATIONS: tuple[Ablation, ...] = (
    FULL,
    Ablation("no-web", workers=ALL_WORKERS - {"web"}),
    Ablation("no-scholarly", workers=ALL_WORKERS - {"scholarly"}),
    Ablation("no-multimodal", workers=ALL_WORKERS - {VISUAL_ROUTE}),
    # Scout role removed: text search off, the visual reader still runs.
    Ablation("no-scout", workers=frozenset({VISUAL_ROUTE})),
    Ablation("no-verifier", verifier=False),
    Ablation("no-sufficiency", sufficiency=False),
    Ablation("no-contradiction", contradiction=False),
)


def by_name(name: str) -> Ablation:
    for config in CONFIGURATIONS:
        if config.name == name:
            return config
    raise KeyError(
        f"unknown ablation {name!r}; use one of {[c.name for c in CONFIGURATIONS]}"
    )
