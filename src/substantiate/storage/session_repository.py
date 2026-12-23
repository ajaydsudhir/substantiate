"""Session-schema repository. Purge deletes session data only.

Persistent rows (sources, evidence, vectors) are never touched here, so a purge
leaves the knowledge base intact. Child rows (claims, relationships, trace)
go with their investigation through ON DELETE CASCADE in the schema.
"""

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.investigation import Investigation, TraceEvent
from substantiate.storage.orm import (
    ClaimRow,
    EvidenceRelationshipRow,
    InvestigationRow,
    TraceEventRow,
)


class SessionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_investigation(self, investigation: Investigation) -> None:
        self._session.add(
            InvestigationRow(
                id=investigation.id,
                session_id=investigation.session_id,
                query=investigation.query,
                query_type=investigation.query_type.value
                if investigation.query_type
                else None,
                status=investigation.status.value,
                created_at=investigation.created_at,
            )
        )
        self._session.flush()

    def get_investigation(self, investigation_id: UUID) -> Investigation | None:
        row = self._session.get(InvestigationRow, investigation_id)
        if row is None:
            return None
        return Investigation.model_validate(
            {
                "id": row.id,
                "session_id": row.session_id,
                "query": row.query,
                "query_type": row.query_type,
                "status": row.status,
                "created_at": row.created_at,
            }
        )

    def add_claim(self, claim: Claim) -> None:
        self._session.add(
            ClaimRow(
                id=claim.id,
                investigation_id=claim.investigation_id,
                text=claim.text,
                claim_type=claim.claim_type,
                temporal_scope=claim.temporal_scope.model_dump(mode="json"),
                required_evidence=claim.required_evidence.model_dump(mode="json"),
                verification_status=claim.verification_status.value,
            )
        )
        self._session.flush()

    def add_relationship(self, relationship: EvidenceRelationship) -> None:
        self._session.add(
            EvidenceRelationshipRow(
                claim_id=relationship.claim_id,
                evidence_id=relationship.evidence_id,
                relationship_type=relationship.relationship_type.value,
                explanation=relationship.explanation,
                verification_method=relationship.verification_method.value,
                verification_status=relationship.verification_status.value,
                verifier_model=relationship.verifier_model,
                prompt_version=relationship.prompt_version,
            )
        )
        self._session.flush()

    def add_trace_event(self, event: TraceEvent) -> None:
        self._session.add(
            TraceEventRow(
                id=event.id,
                investigation_id=event.investigation_id,
                sequence=event.sequence,
                stage=event.stage.value,
                decision=event.decision,
                cost_usd=event.cost_usd,
            )
        )
        self._session.flush()

    def prior_verdicts(
        self, session_id: UUID
    ) -> list[tuple[str, EvidenceRelationship]]:
        """(claim text, verdict) for each verdict this session has, oldest first."""
        rows = self._session.execute(
            select(ClaimRow.text, EvidenceRelationshipRow)
            .join(ClaimRow, EvidenceRelationshipRow.claim_id == ClaimRow.id)
            .join(InvestigationRow, ClaimRow.investigation_id == InvestigationRow.id)
            .where(InvestigationRow.session_id == session_id)
            .order_by(InvestigationRow.created_at, EvidenceRelationshipRow.claim_id)
        ).all()
        return [
            (
                text,
                EvidenceRelationship(
                    claim_id=row.claim_id,
                    evidence_id=row.evidence_id,
                    relationship_type=row.relationship_type,
                    explanation=row.explanation,
                    verification_method=row.verification_method,
                    verification_status=row.verification_status,
                    verifier_model=row.verifier_model,
                    prompt_version=row.prompt_version,
                ),
            )
            for text, row in rows
        ]

    def purge(self, session_id: UUID) -> int:
        """Delete every investigation of one session, and everything under it.

        Returns the number of investigations removed.
        """
        deleted = self._session.scalars(
            delete(InvestigationRow)
            .where(InvestigationRow.session_id == session_id)
            .returning(InvestigationRow.id)
        ).all()
        return len(deleted)
