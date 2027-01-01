"""Worker contract and bounds (architecture section 4.3).

A worker takes one task and a budget, searches and reads sources, and returns
the evidence it stored with a short reason. It writes no conclusions: the
orchestrator verifies and decides. This module has no LangGraph imports (ADR 0009).
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol
from urllib.parse import urlsplit
from uuid import UUID

from substantiate.domain.budget import Budget
from substantiate.domain.investigation import EvidenceBundle
from substantiate.sources.descriptor import Domain


@dataclass(frozen=True)
class Bounds:
    """Limits one worker must respect. A deny entry also covers its subdomains."""

    max_steps: int  # every tool call, cheap or not
    max_calls: int  # tool calls that reach the network or a model
    allowed_domains: frozenset[str] | None = None  # None: any host not denied
    denied_domains: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if self.max_steps < 1:
            raise ValueError("max_steps must be at least 1")
        if self.max_calls < 1:
            raise ValueError("max_calls must be at least 1")

    def permits_url(self, url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower()
        if not host:
            return False
        if _covers(host, self.denied_domains):
            return False
        if self.allowed_domains is None:
            return True
        return _covers(host, self.allowed_domains)


def _covers(host: str, domains: Iterable[str]) -> bool:
    # "example.com" covers "example.com" and "www.example.com", not "evilexample.com".
    return any(
        host == d or host.endswith("." + d) for d in (x.lower() for x in domains)
    )


@dataclass(frozen=True)
class VisualCandidate:
    """A page or figure image the multimodal worker may read. Bytes are never logged."""

    evidence_id: UUID
    image: bytes = field(repr=False)


class SearchReason(StrEnum):
    """Why a search runs (ADR 0028): the first search, a gap in the evidence, a conflict
    between sources, or evidence older than the claim's period."""

    INITIAL = "initial"
    GAP = "gap"
    CONFLICT = "conflict"
    STALE = "stale"


@dataclass(frozen=True)
class WorkerTask:
    investigation_id: UUID
    claim_id: UUID | None
    query: str
    visual_candidates: tuple[VisualCandidate, ...] = ()
    reason: SearchReason = SearchReason.INITIAL
    # Domains the question touches; the domain route searches only their sources.
    domains: tuple[Domain, ...] = ()
    # Wall-clock time (epoch seconds) after which no new search route starts. Fast mode.
    deadline: float | None = None

    def __post_init__(self) -> None:
        if not self.query.strip():
            raise ValueError("query must not be blank")


@dataclass(frozen=True)
class Finding:
    """A place a worker read on a page or figure, with the reading quoted from it.

    `bbox` is (x0, y0, x1, y1) in page-image fractions, top-left origin, or None.
    """

    evidence_id: UUID
    reading: str
    bbox: tuple[float, float, float, float] | None = None


@dataclass(frozen=True)
class WorkerRun:
    """What a worker returns: the bundle, the budget after its calls, and its gaps."""

    bundle: EvidenceBundle
    budget: Budget
    gaps: tuple[str, ...] = ()
    findings: tuple[Finding, ...] = ()
    # Evidence ids from the stored knowledge base. Verification checks these first.
    stored: tuple[UUID, ...] = ()


class Worker(Protocol):
    name: str

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun: ...
