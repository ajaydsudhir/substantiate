"""Session-schema repository. Purge deletes session data only.

Persistent rows (sources, evidence, vectors) are never touched here, so a purge
leaves the knowledge base intact. Child rows (claims, relationships, trace)
go with their investigation through ON DELETE CASCADE in the schema.
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.investigation import (
    AgentName,
    Investigation,
    InvestigationRecord,
    InvestigationStatus,
    TraceEvent,
)
from substantiate.domain.sessions import ResearchSession
from substantiate.storage.orm import (
    ClaimRow,
    DailySpendRow,
    EvidenceOccurrenceRow,
    EvidenceRelationshipRow,
    EvidenceRow,
    InvestigationRow,
    SessionRow,
    SessionUploadRow,
    SourceRow,
    TraceEventRow,
)


class SessionBusy(Exception):
    """The session has a question still running. Close it after the answer."""


def _relationship(row: EvidenceRelationshipRow) -> EvidenceRelationship:
    return EvidenceRelationship(
        claim_id=row.claim_id,
        evidence_id=row.evidence_id,
        relationship_type=row.relationship_type,
        explanation=row.explanation,
        verification_method=row.verification_method,
        verification_status=row.verification_status,
        verifier_model=row.verifier_model,
        prompt_version=row.prompt_version,
    )


def _session_from_row(row: SessionRow) -> ResearchSession:
    return ResearchSession(
        id=row.id,
        created_at=row.created_at,
        last_seen_at=row.last_seen_at,
        closed_at=row.closed_at,
    )


# Live-activity events kept per run. A long run drops its oldest events first.
ACTIVITY_LIMIT = 200


class SessionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def open_session(self, session_id: UUID, now: datetime) -> ResearchSession:
        row = SessionRow(
            id=session_id, created_at=now, last_seen_at=now, closed_at=None
        )
        self._session.add(row)
        self._session.flush()
        return _session_from_row(row)

    def get_session(
        self, session_id: UUID, *, for_update: bool = False
    ) -> ResearchSession | None:
        """`for_update` takes the session row lock until the transaction ends. Asking
        a question and closing or expiring a session both take it, so their checks
        cannot interleave across processes."""
        row = self._session.get(SessionRow, session_id, with_for_update=for_update)
        return _session_from_row(row) if row is not None else None

    def stale_session_ids(self, cutoff: datetime) -> list[UUID]:
        """Open sessions whose last activity is before `cutoff`."""
        return list(
            self._session.scalars(
                select(SessionRow.id).where(
                    SessionRow.closed_at.is_(None), SessionRow.last_seen_at < cutoff
                )
            ).all()
        )

    def touch(self, session_id: UUID, now: datetime) -> None:
        """Record activity, which restarts the expiry clock."""
        row = self._session.get(SessionRow, session_id)
        if row is not None:
            row.last_seen_at = now
            self._session.flush()

    def has_running(self, session_id: UUID) -> bool:
        """True while a question is running. A run paused for review has no task and
        is not running; close and expire abandon it instead (see _abandon_paused)."""
        found = self._session.scalars(
            select(InvestigationRow.id)
            .where(
                InvestigationRow.session_id == session_id,
                InvestigationRow.status == InvestigationStatus.RUNNING.value,
                InvestigationRow.review_snapshot.is_(None),
            )
            .limit(1)
        ).first()
        return found is not None

    def _abandon_paused(self, session_id: UUID) -> None:
        """Fail the session's paused runs and commit the spending they made so far.

        A paused run can be closed or expire without a decision. Its spend is committed
        here, once, before its rows are purged. The snapshot is dropped with the run.
        """
        paused = self._session.scalars(
            select(InvestigationRow).where(
                InvestigationRow.session_id == session_id,
                InvestigationRow.status == InvestigationStatus.RUNNING.value,
                InvestigationRow.review_snapshot.is_not(None),
            )
        ).all()
        for row in paused:
            row.status = InvestigationStatus.FAILED.value
            row.failure = "abandoned_while_paused"
            row.review_snapshot = None
            self._commit_to_day(row.created_at, row.spent_usd or Decimal(0))
        self._session.flush()

    def close(self, session_id: UUID, now: datetime) -> int:
        """Mark the session closed and purge its data. Returns investigations removed.

        Refuses with SessionBusy while a question is running, so a purge never drops
        a run whose spending is not yet committed. Closing again is harmless: the
        mark keeps its first time and nothing is left to purge.
        """
        row = self._session.get(SessionRow, session_id, with_for_update=True)
        if self.has_running(session_id):
            raise SessionBusy(str(session_id))
        self._abandon_paused(session_id)
        if row is not None and row.closed_at is None:
            row.closed_at = now
            self._session.flush()
        return self.purge(session_id)

    def expire(self, session_id: UUID, cutoff: datetime, now: datetime) -> bool:
        """Close and purge the session only if it is still open, idle before `cutoff`
        and has no running question. The check runs under the row lock, so a question
        that renewed the session after the idle list was read keeps it open.
        Returns False when the session was left open."""
        return self.expire_listing_sources(session_id, cutoff, now) is not None

    def expire_listing_sources(
        self, session_id: UUID, cutoff: datetime, now: datetime
    ) -> list[UUID] | None:
        """As `expire`. Returns the removed upload sources (their page folders are
        deleted by the caller), or None when the session was left open."""
        row = self._session.get(SessionRow, session_id, with_for_update=True)
        if row is None or row.closed_at is not None or row.last_seen_at >= cutoff:
            return None
        if self.has_running(session_id):
            return None
        self._abandon_paused(session_id)
        row.closed_at = now
        self._session.flush()
        sources = self.session_source_ids(session_id)
        self.purge(session_id)
        return sources

    def session_source_ids(self, session_id: UUID) -> list[UUID]:
        """The upload sources of one session, read before its purge removes them."""
        return list(
            self._session.scalars(
                select(SourceRow.id).where(SourceRow.session_id == session_id)
            )
        )

    def record_event(
        self, investigation_id: UUID, event: dict[str, Any], *, now: datetime
    ) -> None:
        """Note one live-activity event. An end event also counts the finished node."""
        row = self._session.get(InvestigationRow, investigation_id)
        if row is None:
            return
        stamped = {**event, "at": now.isoformat()}
        # A new list, so the JSONB change is saved.
        row.activity = [*(row.activity or []), stamped][-ACTIVITY_LIMIT:]
        if event["event"] == "end":
            row.stage = str(event["node"])
            row.steps += 1
        self._session.flush()

    def finish(
        self,
        investigation_id: UUID,
        *,
        answer: str,
        answer_status: str,
        gaps: Sequence[str],
        spent_usd: Decimal,
        claims: Sequence[Claim],
        relationships: Sequence[EvidenceRelationship],
        trace: Sequence[TraceEvent],
        answer_claim_ids: Sequence[UUID],
        answer_confidence: str,
    ) -> bool:
        """Store a finished run: its answer, claims, verdicts and trace together.

        Returns False, and stores nothing, when the investigation is gone, for
        example because its session was closed while the run was going.
        """
        row = self._session.get(InvestigationRow, investigation_id)
        if row is None:
            return False
        row.status = InvestigationStatus.ANSWERED.value
        row.finished_at = datetime.now(UTC)
        row.answer = answer
        row.answer_status = answer_status
        row.gaps = list(gaps)
        row.answer_claim_ids = [str(claim_id) for claim_id in answer_claim_ids]
        row.answer_confidence = answer_confidence
        row.spent_usd = spent_usd
        row.review_snapshot = None
        self._commit_to_day(row.created_at, spent_usd)
        for claim in claims:
            self.add_claim(claim)
        for relationship in relationships:
            self.add_relationship(relationship)
        for event in trace:
            self.add_trace_event(event)
        self._session.flush()
        return True

    def fail(
        self, investigation_id: UUID, reason: str, *, reserved_usd: Decimal
    ) -> None:
        """Mark a run failed. `reason` is a short error name, not a message or a key.

        A failed run does not return its spending, so the day keeps `reserved_usd`
        (the per-run cap) for it. That overstates the spend and never understates it.
        """
        row = self._session.get(InvestigationRow, investigation_id)
        if row is not None:
            row.status = InvestigationStatus.FAILED.value
            row.finished_at = datetime.now(UTC)
            row.failure = reason
            row.review_snapshot = None
            self._commit_to_day(row.created_at, reserved_usd)
            self._session.flush()

    def fail_interrupted(self, *, reserved_usd: Decimal) -> int:
        """Fail runs left RUNNING by a process that stopped. Paused runs are kept.

        An in-process run has no task after a restart, so it can never finish. Each
        is failed the way `fail` does, keeping its per-run cap on the day ledger.
        Returns how many runs were failed.
        """
        rows = self._session.scalars(
            select(InvestigationRow).where(
                InvestigationRow.status == InvestigationStatus.RUNNING.value,
                InvestigationRow.review_snapshot.is_(None),
            )
        ).all()
        now = datetime.now(UTC)
        for row in rows:
            row.status = InvestigationStatus.FAILED.value
            row.failure = "interrupted_by_restart"
            row.finished_at = now
            self._commit_to_day(row.created_at, reserved_usd)
        self._session.flush()
        return len(rows)

    def request_cancel(self, investigation_id: UUID) -> bool:
        """Ask a running run to stop at its next node boundary (task 7.5).

        Returns False when the run is not running. A paused run has no node running
        and no worker to notice the flag, so it is cancelled here, keeping the spend
        it had when it paused.
        """
        row = self._session.get(InvestigationRow, investigation_id)
        if row is None or row.status != InvestigationStatus.RUNNING.value:
            return False
        if row.review_snapshot is not None:
            self.cancel(investigation_id, row.spent_usd or Decimal(0))
            return True
        row.cancel_requested = True
        self._session.flush()
        return True

    def cancel_requested(self, investigation_id: UUID) -> bool:
        row = self._session.get(InvestigationRow, investigation_id)
        return row is not None and bool(row.cancel_requested)

    def cancel(self, investigation_id: UUID, spent_usd: Decimal) -> None:
        """Mark a run cancelled and keep the spend it made before it stopped.

        Unlike fail, the spend is real and is committed to the day ledger as is.
        """
        row = self._session.get(InvestigationRow, investigation_id)
        if row is not None:
            row.status = InvestigationStatus.CANCELLED.value
            row.finished_at = datetime.now(UTC)
            row.spent_usd = spent_usd
            row.review_snapshot = None
            self._commit_to_day(row.created_at, spent_usd)
            self._session.flush()

    def save_pause(
        self, investigation_id: UUID, snapshot: dict[str, Any], spent_usd: Decimal
    ) -> bool:
        """Keep a paused run's state so a restarted process can resume it.

        The run stays RUNNING, so it keeps its session slot. Nothing is committed to
        the day ledger here: finish commits the run's total once, and a run abandoned
        while paused commits what it had spent (see _abandon_paused). Returns False
        when the run is not running.
        """
        row = self._session.get(InvestigationRow, investigation_id)
        if row is None or row.status != InvestigationStatus.RUNNING.value:
            return False
        row.review_snapshot = snapshot
        row.spent_usd = spent_usd
        self._session.flush()
        return True

    def load_pause(self, investigation_id: UUID) -> dict[str, Any] | None:
        """The saved state of a paused run, or None if it is not paused."""
        row = self._session.get(InvestigationRow, investigation_id)
        if row is None or row.status != InvestigationStatus.RUNNING.value:
            return None
        return row.review_snapshot

    def clear_pause(self, investigation_id: UUID) -> bool:
        """Mark a paused run as resumed. Returns False if it was not paused."""
        row = self._session.get(InvestigationRow, investigation_id)
        if row is None or row.review_snapshot is None:
            return False
        row.review_snapshot = None
        self._session.flush()
        return True

    def _commit_to_day(self, created_at: datetime, amount: Decimal) -> None:
        """Add to the UTC day's committed total in one atomic upsert.

        A read-then-insert loses a race: two runs ending on the same new day both see
        no row, and the second insert fails. ON CONFLICT makes the second add the
        amount to the first's row, and waits for the first run's commit to do so.
        """
        day = created_at.astimezone(UTC).date()
        insert = pg_insert(DailySpendRow).values(day=day, committed_usd=amount)
        self._session.execute(
            insert.on_conflict_do_update(
                index_elements=[DailySpendRow.day],
                set_={
                    "committed_usd": DailySpendRow.committed_usd
                    + insert.excluded.committed_usd
                },
            )
        )
        self._session.flush()

    def get_record(self, investigation_id: UUID) -> InvestigationRecord | None:
        row = self._session.get(InvestigationRow, investigation_id)
        if row is None:
            return None
        investigation = Investigation.model_validate(
            {
                "id": row.id,
                "session_id": row.session_id,
                "query": row.query,
                "query_type": row.query_type,
                "status": row.status,
                "created_at": row.created_at,
                "options": row.options or {},
            }
        )
        return InvestigationRecord(
            investigation=investigation,
            stage=row.stage,
            steps=row.steps,
            answer=row.answer,
            answer_status=row.answer_status,
            gaps=tuple(row.gaps or ()),
            answer_claim_ids=tuple(UUID(v) for v in row.answer_claim_ids or ()),
            answer_confidence=row.answer_confidence,
            spent_usd=row.spent_usd,
            failure=row.failure,
            review_pending=row.review_snapshot is not None,
            finished_at=row.finished_at,
            activity=tuple(row.activity or ()),
        )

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
                options=dict(investigation.options),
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
                human_confirmed=claim.human_confirmed,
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
                span=relationship.span.model_dump(mode="json")
                if relationship.span is not None
                else None,
                span_kind=relationship.span.kind
                if relationship.span is not None
                else None,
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
                agent=event.agent.value if event.agent is not None else None,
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

    def day_commitment(self, since: datetime) -> tuple[Decimal, int]:
        """(money committed by finished and failed runs, runs still running) since
        `since`. The first part comes from the ledger, which purge does not touch."""
        start = since.astimezone(UTC).date()
        committed = self._session.scalar(
            select(func.coalesce(func.sum(DailySpendRow.committed_usd), 0)).where(
                DailySpendRow.day >= start
            )
        )
        open_runs = self._session.scalar(
            select(func.count(InvestigationRow.id)).where(
                InvestigationRow.created_at >= since,
                InvestigationRow.status == InvestigationStatus.RUNNING.value,
            )
        )
        return Decimal(committed or 0), int(open_runs or 0)

    def list_trace(self, investigation_id: UUID) -> list[TraceEvent]:
        rows = self._session.scalars(
            select(TraceEventRow)
            .where(TraceEventRow.investigation_id == investigation_id)
            .order_by(TraceEventRow.sequence)
        ).all()
        return [
            TraceEvent(
                id=row.id,
                investigation_id=row.investigation_id,
                sequence=row.sequence,
                stage=row.stage,
                decision=row.decision,
                cost_usd=row.cost_usd,
                agent=AgentName(row.agent) if row.agent is not None else None,
            )
            for row in rows
        ]

    def list_claims(
        self, investigation_id: UUID
    ) -> list[tuple[Claim, list[EvidenceRelationship]]]:
        """Each claim of the investigation with its verdicts, in creation order."""
        claim_rows = self._session.scalars(
            select(ClaimRow)
            .where(ClaimRow.investigation_id == investigation_id)
            .order_by(ClaimRow.id)
        ).all()
        claims: list[tuple[Claim, list[EvidenceRelationship]]] = []
        for row in claim_rows:
            verdicts = self._session.scalars(
                select(EvidenceRelationshipRow)
                .where(EvidenceRelationshipRow.claim_id == row.id)
                .order_by(EvidenceRelationshipRow.evidence_id)
            ).all()
            claims.append(
                (
                    Claim.model_validate(
                        {
                            "id": row.id,
                            "investigation_id": row.investigation_id,
                            "text": row.text,
                            "claim_type": row.claim_type,
                            "temporal_scope": row.temporal_scope,
                            "required_evidence": row.required_evidence,
                            "verification_status": row.verification_status,
                            "human_confirmed": row.human_confirmed,
                        }
                    ),
                    [_relationship(v) for v in verdicts],
                )
            )
        return claims

    def link_upload(
        self,
        session_id: UUID,
        sha256: str,
        *,
        filename: str,
        kind: str,
        size_bytes: int,
        now: datetime,
    ) -> bool:
        """Attach an upload to a session. Returns False if it was already attached."""
        if self._session.get(SessionUploadRow, (session_id, sha256)) is not None:
            return False
        self._session.add(
            SessionUploadRow(
                session_id=session_id,
                sha256=sha256,
                filename=filename,
                kind=kind,
                size_bytes=size_bytes,
                created_at=now,
            )
        )
        self._session.flush()
        return True

    def unlink_session_uploads(self, session_id: UUID) -> list[str]:
        """Remove a session's upload references. Returns the hashes that no session
        refers to any more: their blobs can go, once the blob lock is held."""
        released = set(
            self._session.scalars(
                delete(SessionUploadRow)
                .where(SessionUploadRow.session_id == session_id)
                .returning(SessionUploadRow.sha256)
            ).all()
        )
        return sorted(sha for sha in released if not self.upload_is_referenced(sha))

    def upload_is_referenced(self, sha256: str) -> bool:
        found = self._session.scalar(
            select(SessionUploadRow.sha256).where(SessionUploadRow.sha256 == sha256)
        )
        return found is not None

    def purge(self, session_id: UUID) -> int:
        """Delete every investigation of one session, and everything under it.

        Returns the number of investigations removed.
        """
        deleted = self._session.scalars(
            delete(InvestigationRow)
            .where(InvestigationRow.session_id == session_id)
            .returning(InvestigationRow.id)
        ).all()
        self._purge_scoped_content(session_id)
        return len(deleted)

    def _purge_scoped_content(self, session_id: UUID) -> None:
        """Delete one session's uploaded sources, their passages and their places.

        Relationships are removed first: they point at evidence, and a session's
        passages are referenced by no other scope. Parent and child passages go in
        one statement, so the parent foreign key sees both gone at once.
        """
        session_evidence = select(EvidenceRow.id).where(
            EvidenceRow.session_id == session_id
        )
        session_sources = select(SourceRow.id).where(SourceRow.session_id == session_id)
        self._session.execute(
            delete(EvidenceRelationshipRow).where(
                EvidenceRelationshipRow.evidence_id.in_(session_evidence)
            )
        )
        self._session.execute(
            delete(EvidenceOccurrenceRow).where(
                EvidenceOccurrenceRow.source_id.in_(session_sources)
            )
        )
        self._session.execute(
            delete(EvidenceRow).where(EvidenceRow.session_id == session_id)
        )
        self._session.execute(
            delete(SourceRow).where(SourceRow.session_id == session_id)
        )
