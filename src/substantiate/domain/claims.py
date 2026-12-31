from datetime import date
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from substantiate.domain.enums import (
    Modality,
    RelationshipType,
    VerificationMethod,
    VerificationStatus,
)
from substantiate.domain.spans import Span


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class TemporalScope(_Model):
    """Period the claim is about. Open ends mean no limit on that side."""

    start: date | None = None
    end: date | None = None

    @model_validator(mode="after")
    def check_order(self) -> Self:
        if self.start is not None and self.end is not None and self.start > self.end:
            raise ValueError("temporal scope starts after it ends")
        return self


# Modalities a claim accepts as text. Parser evidence typed by its kind (email,
# filing facts, transcripts...) stays citable as text.
TEXTUAL_MODALITIES: frozenset[Modality] = frozenset(
    {
        Modality.TEXT,
        Modality.STRUCTURED_RECORD,
        Modality.FILING_FACT,
        Modality.EMAIL,
        Modality.HEALTH_RECORD,
        Modality.TRANSCRIPT,
    }
)


class RequiredEvidence(_Model):
    """What the evidence must look like before a claim can be called supported."""

    modalities: frozenset[Modality] = TEXTUAL_MODALITIES
    min_independent_sources: int = Field(default=1, ge=1)


class Claim(_Model):
    id: UUID
    investigation_id: UUID
    text: str = Field(min_length=1)
    claim_type: str = Field(min_length=1)
    temporal_scope: TemporalScope = TemporalScope()
    required_evidence: RequiredEvidence = RequiredEvidence()
    verification_status: VerificationStatus = VerificationStatus.PENDING
    # A person confirmed this claim in a review. The verdict is still the system's.
    human_confirmed: bool = False


class EvidenceRelationship(_Model):
    claim_id: UUID
    evidence_id: UUID
    relationship_type: RelationshipType
    explanation: str = Field(min_length=1)
    verification_method: VerificationMethod
    verification_status: VerificationStatus
    verifier_model: str | None = None
    prompt_version: str | None = None
    # Where in the evidence the verdict was judged: the quoted span, when one exists.
    span: Span | None = None

    @model_validator(mode="after")
    def check_model_provenance(self) -> Self:
        # A model verdict must name the model and prompt that produced it,
        # so a later run can be compared with it.
        if self.verification_method is VerificationMethod.MODEL and not (
            self.verifier_model and self.prompt_version
        ):
            raise ValueError(
                "model verification needs verifier_model and prompt_version"
            )
        return self
