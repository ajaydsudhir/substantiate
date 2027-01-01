from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from substantiate.domain.enums import QueryType


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class InvestigationStatus(StrEnum):
    RUNNING = "running"
    ANSWERED = "answered"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Stage(StrEnum):
    INTERPRET = "interpret"
    DECOMPOSE = "decompose"
    PLAN = "plan"
    RETRIEVE = "retrieve"
    INGEST = "ingest"
    VERIFY = "verify"
    EXTRACT = "extract"
    ASSESS = "assess"
    INVESTIGATE = "investigate"
    REFRESH = "refresh"
    REVIEW = "review"
    ANSWER = "answer"


class AgentName(StrEnum):
    """The agent that made a trace decision (ADR 0027), for agents that write events."""

    ORCHESTRATOR = "orchestrator"
    SCOUT = "scout"
    VERIFIER = "verifier"
    WRITER = "writer"
    REVIEWER = "reviewer"


class Investigation(_Model):
    id: UUID
    session_id: UUID
    query: str = Field(min_length=1)
    query_type: QueryType | None = None
    status: InvestigationStatus = InvestigationStatus.RUNNING
    created_at: datetime
    # Scope, review, low-cost and time-gate choices, shown with the question.
    options: dict[str, JsonValue] = Field(default_factory=dict)

    @model_validator(mode="after")
    def require_timezone(self) -> Self:
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")
        return self


class TraceEvent(_Model):
    """One recorded decision. Events are ordered by sequence within an investigation."""

    id: UUID
    investigation_id: UUID
    sequence: int = Field(ge=0)
    stage: Stage
    decision: dict[str, JsonValue]
    cost_usd: Decimal = Field(default=Decimal(0), ge=0)
    # None only for events recorded before agents were named (11.1).
    agent: AgentName | None = None


class EvidenceBundle(_Model):
    """What one worker returns: evidence references and a short reason only."""

    investigation_id: UUID
    worker: str = Field(min_length=1)
    evidence_ids: tuple[UUID, ...]
    rationale: str = Field(max_length=500)

    @model_validator(mode="after")
    def check_unique_ids(self) -> Self:
        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("evidence_ids must not repeat")
        return self


class InvestigationRecord(_Model):
    """An investigation as stored: its run state and, once the run ends, its answer."""

    investigation: Investigation
    stage: str | None = None
    steps: int = Field(default=0, ge=0)
    answer: str | None = None
    answer_status: str | None = None
    gaps: tuple[str, ...] = ()
    answer_claim_ids: tuple[UUID, ...] = ()
    answer_confidence: str | None = None
    spent_usd: Decimal | None = Field(default=None, ge=0)
    failure: str | None = None
    # True while the run waits for a person's decision (ADR 0018).
    review_pending: bool = False
    # Set when the run ends (answered, failed or cancelled).
    finished_at: datetime | None = None
    # Live activity events, oldest first (see orchestration.run._activity_event).
    activity: tuple[dict[str, JsonValue], ...] = ()
