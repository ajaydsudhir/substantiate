"""Request and response bodies. They are the public contract shown in OpenAPI."""

from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Final, Literal, Self, cast
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    SecretStr,
    field_validator,
    model_validator,
)

from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.investigation import InvestigationRecord, TraceEvent
from substantiate.domain.review import ReviewAction
from substantiate.domain.sessions import ResearchSession
from substantiate.domain.spans import Span
from substantiate.ingestion.page_store import PAGE_RENDER_SCALE
from substantiate.orchestration.decisions import MAX_ACTIONS
from substantiate.storage.views import EvidenceView
from substantiate.verification.citation import SUPPORTING


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SessionOut(_Out):
    id: UUID
    status: Literal["open", "closed"]
    created_at: datetime
    last_seen_at: datetime
    closed_at: datetime | None

    @classmethod
    def of(cls, session: ResearchSession) -> SessionOut:
        return cls(
            id=session.id,
            status="open" if session.is_open else "closed",
            created_at=session.created_at,
            last_seen_at=session.last_seen_at,
            closed_at=session.closed_at,
        )


class SessionClosedOut(_Out):
    id: UUID
    status: Literal["closed"]
    purged_investigations: int


QUERY_MAX_CHARS = 500


class ProviderKeysIn(BaseModel):
    """Keys for one run. Used for that run only: never stored, logged or exported.
    Omitted keys fall back to the server's .env."""

    model_config = ConfigDict(extra="forbid")

    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    tavily_api_key: SecretStr | None = None

    def supplied(self) -> dict[str, str]:
        """Provider name -> key value, for the keys that were sent."""
        pairs = {
            "openai": self.openai_api_key,
            "anthropic": self.anthropic_api_key,
            "gemini": self.gemini_api_key,
            "tavily": self.tavily_api_key,
        }
        return {
            name: secret.get_secret_value()
            for name, secret in pairs.items()
            if secret is not None and secret.get_secret_value()
        }


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=QUERY_MAX_CHARS)
    # "github" asks the same question again in the same session, searching only the
    # GitHub repositories. Earlier evidence in the session is kept.
    source: Literal["all", "github"] = "all"
    # Pause the run at the decision points of ADR 0018 for a person to decide.
    review: bool = False
    # Also pause before the answer, so a person can confirm or search first.
    review_before_answer: bool = False
    # Cheap models only, no vision worker, one iteration, and the lower
    # LOW_COST_CAP_USD cap. Never raises the normal cap.
    low_cost: bool = False
    # "fast": the answer with its claims and evidence within settings.time_gate_seconds
    # (300 s by default). No search route starts after that, and the run answers with
    # the evidence collected so far. Fast mode takes no review pause.
    # "normal": no time limit.
    mode: Literal["normal", "fast"] = "normal"
    keys: ProviderKeysIn | None = None

    @field_validator("query")
    @classmethod
    def not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("query must not be blank")
        return stripped

    @model_validator(mode="after")
    def before_answer_needs_review(self) -> Self:
        if self.review_before_answer and not self.review:
            raise ValueError("review_before_answer needs review")
        return self

    @model_validator(mode="after")
    def fast_takes_no_review(self) -> Self:
        if self.mode == "fast" and (self.review or self.review_before_answer):
            raise ValueError(
                "fast mode takes no review pause; use normal mode to review"
            )
        return self


class AskOut(_Out):
    investigation_id: UUID
    session_id: UUID
    status: Literal["running"]


StatusOut = Literal["running", "awaiting_review", "answered", "failed", "cancelled"]


def status_of(record: InvestigationRecord) -> StatusOut:
    """The status a client sees: a run waiting for a person is `awaiting_review`."""
    if record.review_pending:
        return "awaiting_review"
    return cast(StatusOut, record.investigation.status.value)


EXCERPT_CHARS: Final = 400


class CandidateOut(_Out):
    """One piece of evidence the run judged for the claim under review."""

    evidence_id: UUID
    relationship_type: str
    verification_status: str
    explanation: str
    origin: str | None
    excerpt: str


class ReviewClaimOut(_Out):
    """A claim the run holds while it waits, with its status so far."""

    id: UUID
    text: str
    verification_status: str


class ReviewOut(_Out):
    """The decision point a paused run waits at, and the claims it holds."""

    key: str
    reason: str
    claim_id: UUID | None
    claim_text: str | None
    candidates: list[CandidateOut]
    claims: list[ReviewClaimOut]


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    actions: list[ReviewAction] = Field(min_length=1, max_length=MAX_ACTIONS)
    # Keys for the resumed run. Not stored: send them again if the run needs them.
    keys: ProviderKeysIn | None = None


class DecisionOut(_Out):
    investigation_id: UUID
    status: Literal["running"]


class CancelOut(_Out):
    investigation_id: UUID
    status: Literal["cancel_requested"]


class InvestigationOut(_Out):
    id: UUID
    session_id: UUID
    query: str
    status: StatusOut
    stage: str | None
    steps: int
    answer: str | None
    answer_status: str | None
    answer_confidence: str | None
    gaps: list[str]
    spent_usd: Decimal | None
    cost_cap_usd: Decimal | None
    failure: str | None
    created_at: datetime
    # What the person chose for this question (scope, review, low-cost, time gate).
    options: dict[str, Any]
    finished_at: datetime | None
    # Live activity, oldest first: each node start and finish, with agent and claim.
    activity: list[dict[str, Any]]

    @classmethod
    def of(
        cls, record: InvestigationRecord, *, cost_cap_usd: Decimal | None
    ) -> InvestigationOut:
        investigation = record.investigation
        return cls(
            cost_cap_usd=cost_cap_usd,
            id=investigation.id,
            session_id=investigation.session_id,
            query=investigation.query,
            status=status_of(record),
            stage=record.stage,
            steps=record.steps,
            answer=record.answer,
            answer_status=record.answer_status,
            answer_confidence=record.answer_confidence,
            gaps=list(record.gaps),
            spent_usd=record.spent_usd,
            failure=record.failure,
            created_at=investigation.created_at,
            options=dict(investigation.options),
            finished_at=record.finished_at,
            activity=[dict(item) for item in record.activity],
        )


class TraceEventOut(_Out):
    sequence: int
    stage: str
    decision: dict[str, JsonValue]
    cost_usd: Decimal
    # The agent that made the decision. Null for events recorded before agents existed.
    agent: str | None = None

    @classmethod
    def of(cls, event: TraceEvent) -> TraceEventOut:
        return cls(
            sequence=event.sequence,
            stage=event.stage.value,
            decision=event.decision,
            cost_usd=event.cost_usd,
            agent=event.agent.value if event.agent is not None else None,
        )


class RelationshipOut(_Out):
    evidence_id: UUID
    relationship_type: str
    verification_status: str
    verification_method: str
    verifier_model: str | None
    prompt_version: str | None
    explanation: str

    @classmethod
    def of(cls, relationship: EvidenceRelationship) -> RelationshipOut:
        return cls(
            evidence_id=relationship.evidence_id,
            relationship_type=relationship.relationship_type.value,
            verification_status=relationship.verification_status.value,
            verification_method=relationship.verification_method.value,
            verifier_model=relationship.verifier_model,
            prompt_version=relationship.prompt_version,
            explanation=relationship.explanation,
        )


class ClaimOut(_Out):
    id: UUID
    text: str
    claim_type: str
    verification_status: str
    # A person confirmed it; the status is still the system's.
    human_confirmed: bool
    relationships: list[RelationshipOut]

    @classmethod
    def of(cls, claim: Claim, relationships: list[EvidenceRelationship]) -> ClaimOut:
        return cls(
            id=claim.id,
            text=claim.text,
            claim_type=claim.claim_type,
            verification_status=claim.verification_status.value,
            human_confirmed=claim.human_confirmed,
            relationships=[RelationshipOut.of(r) for r in relationships],
        )


class SourceOut(_Out):
    id: UUID
    origin: str
    source_type: str
    publisher: str | None
    published_on: date | None
    credibility_tier: str | None
    credibility_rationale: str | None
    # The stored copy of the fetched page, served through its evidence. Null if none.
    snapshot_url: str | None = None
    # The session's own PDF upload, for the PDF viewer. Null for every global source.
    document_url: str | None = None


class BoundingBoxOut(_Out):
    x0: float
    y0: float
    x1: float
    y1: float


class LocationOut(_Out):
    page: int | None
    section: str | None


class ImageOut(_Out):
    url: str
    # The evidence box in pixels of the served image. None for a crop, which is the
    # evidence itself.
    box_px: BoundingBoxOut | None


class EvidenceOut(_Out):
    id: UUID
    content: str
    modality: str
    extraction_method: str
    location: LocationOut
    bbox: BoundingBoxOut | None
    # Where the passage sits in its source: cell or line range, page box or time range.
    span: Span | None
    source: SourceOut
    image: ImageOut | None

    @classmethod
    def of(
        cls, view: EvidenceView, *, has_image: bool, has_snapshot: bool = False
    ) -> EvidenceOut:
        evidence = view.evidence
        box = evidence.bbox
        image = None
        if has_image:
            page_box = None
            if box is not None and evidence.location.image_path is None:
                page_box = BoundingBoxOut(
                    x0=box.x0 * PAGE_RENDER_SCALE,
                    y0=box.y0 * PAGE_RENDER_SCALE,
                    x1=box.x1 * PAGE_RENDER_SCALE,
                    y1=box.y1 * PAGE_RENDER_SCALE,
                )
            image = ImageOut(url=f"/v1/evidence/{evidence.id}/image", box_px=page_box)
        return cls(
            id=evidence.id,
            content=evidence.content,
            modality=evidence.modality.value,
            extraction_method=evidence.extraction_method,
            location=LocationOut(
                page=evidence.location.page, section=evidence.location.section
            ),
            bbox=BoundingBoxOut(x0=box.x0, y0=box.y0, x1=box.x1, y1=box.y1)
            if box is not None
            else None,
            span=view.span,
            source=SourceOut(
                id=view.source.id,
                origin=view.source.origin,
                source_type=view.source.source_type,
                publisher=view.source.publisher,
                published_on=view.source.published_on,
                credibility_tier=view.source.credibility_tier,
                credibility_rationale=view.source.credibility_rationale,
                snapshot_url=(
                    f"/v1/evidence/{evidence.id}/snapshot" if has_snapshot else None
                ),
                document_url=(
                    f"/v1/uploads/{view.source.snapshot_sha256}/document"
                    if view.source.session_id is not None
                    and view.source.snapshot_sha256 is not None
                    else None
                ),
            ),
            image=image,
        )


class CitedEvidenceOut(_Out):
    """One supporting passage a claim cites, with the verdict that cites it."""

    evidence_id: UUID
    excerpt: str
    # The name the UI shows for the source: its publisher, or its origin.
    display: str
    origin: str
    source_type: str
    credibility_tier: str | None
    # Why the tier was given (tiering rule or the model's rationale), shown on the card.
    credibility_rationale: str | None
    published_on: date | None
    relationship_type: str
    verification_status: str
    explanation: str

    @classmethod
    def of(
        cls, relationship: EvidenceRelationship, view: EvidenceView
    ) -> CitedEvidenceOut:
        return cls(
            evidence_id=view.evidence.id,
            excerpt=view.evidence.content,
            display=view.source.publisher or view.source.origin,
            origin=view.source.origin,
            source_type=view.source.source_type,
            credibility_tier=view.source.credibility_tier,
            credibility_rationale=view.source.credibility_rationale,
            published_on=view.source.published_on,
            relationship_type=relationship.relationship_type.value,
            verification_status=relationship.verification_status.value,
            explanation=relationship.explanation,
        )


class AnswerClaimOut(_Out):
    """A claim of the answer. `evidence` is empty unless the claim is supported."""

    id: UUID
    text: str
    verification_status: str
    # A person confirmed it; the status is still the system's.
    human_confirmed: bool
    evidence: list[CitedEvidenceOut]

    @classmethod
    def of(
        cls,
        claim: Claim,
        relationships: list[EvidenceRelationship],
        views: Mapping[UUID, EvidenceView],
    ) -> AnswerClaimOut:
        cited = [
            CitedEvidenceOut.of(relationship, views[relationship.evidence_id])
            for relationship in relationships
            if relationship.verification_status in SUPPORTING
            and relationship.evidence_id in views
        ]
        return cls(
            id=claim.id,
            text=claim.text,
            verification_status=claim.verification_status.value,
            human_confirmed=claim.human_confirmed,
            evidence=cited,
        )


class AnswerSentenceOut(_Out):
    """One sentence of the answer body, tied to the claim it states."""

    claim_id: UUID
    text: str


class InvestigationDetailOut(InvestigationOut):
    """The investigation with its claims. Served by the read route, not the export."""

    claims: list[AnswerClaimOut]
    sentences: list[AnswerSentenceOut]
    # Counts of claims whose verification status is "supported". A plain count of the
    # evidence check, not a calibrated confidence (see domain/answer_confidence.py).
    supported_claims: int
    total_claims: int
