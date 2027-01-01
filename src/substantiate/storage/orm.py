"""SQLAlchemy models for the two schemas.

`persistent` holds sources, evidence, vectors and full-text index: kept across sessions.
`session` holds investigations, claims, relationships and trace: purged per session.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ColumnElement,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    or_,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

PERSISTENT = "persistent"
SESSION = "session"
# Scope sentinel for global rows in the unique indexes; see the migration 3a9e4c2b7d18.
NO_SESSION = "'00000000-0000-0000-0000-000000000000'::uuid"
EMBEDDING_DIMENSION = 1024  # Qwen3-Embedding-0.6B, ADR 0005

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class SourceRow(Base):
    __tablename__ = "sources"
    __table_args__ = {"schema": PERSISTENT}

    id: Mapped[UUID] = mapped_column(primary_key=True)
    source_type: Mapped[str] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(Text)
    # One row per work: copies and spellings of one origin share this key.
    lineage_key: Mapped[str] = mapped_column(Text, unique=True)
    publisher: Mapped[str | None] = mapped_column(Text)
    published_on: Mapped[date | None] = mapped_column(Date)
    version: Mapped[str | None] = mapped_column(Text)
    credibility_tier: Mapped[str | None] = mapped_column(Text)
    credibility_rationale: Mapped[str | None] = mapped_column(Text)
    snapshot_sha256: Mapped[str | None] = mapped_column(String(64))
    # NULL: a global work. Set: an upload, seen only by that session and purged with it.
    session_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)


class EvidenceRow(Base):
    __tablename__ = "evidence"
    __table_args__ = (
        # Top-level passages are unique by content within one scope (global, or one
        # session). A figure's description is unique only within its figure, so
        # identical descriptions of two figures both store. NULL scope maps to a
        # sentinel.
        Index(
            "uq_evidence_top_level_hash",
            text(f"COALESCE(session_id, {NO_SESSION})"),
            "content_hash",
            unique=True,
            postgresql_where=text("parent_element_id IS NULL"),
        ),
        Index(
            "uq_evidence_child_hash",
            text(f"COALESCE(session_id, {NO_SESSION})"),
            "parent_element_id",
            "content_hash",
            unique=True,
            postgresql_where=text("parent_element_id IS NOT NULL"),
        ),
        Index(
            "ix_evidence_content_fts",
            text("to_tsvector('english', content)"),
            postgresql_using="gin",
        ),
        Index(
            "ix_evidence_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        {"schema": PERSISTENT},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    source_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{PERSISTENT}.sources.id"), index=True
    )
    parent_element_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{PERSISTENT}.evidence.id")
    )
    content: Mapped[str] = mapped_column(Text)
    modality: Mapped[str] = mapped_column(Text)
    location: Mapped[dict[str, Any]] = mapped_column(JSONB)
    bbox: Mapped[dict[str, float] | None] = mapped_column(JSONB)
    extraction_method: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(VECTOR(EMBEDDING_DIMENSION))
    session_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)


def evidence_visible_to(scope: UUID | None) -> ColumnElement[bool]:
    """Rows a caller may read: global rows, plus rows of its own session. None means
    no session, so global rows only. This is the one rule every read path uses."""
    if scope is None:
        return EvidenceRow.session_id.is_(None)
    return or_(EvidenceRow.session_id.is_(None), EvidenceRow.session_id == scope)


class EvidenceOccurrenceRow(Base):
    """Every place a passage appears. `evidence` keeps one row per content hash."""

    __tablename__ = "evidence_occurrences"
    __table_args__ = (
        UniqueConstraint(
            "evidence_id",
            "source_id",
            "location",
            "position",
            name="uq_occurrence_place",
        ),
        {"schema": PERSISTENT},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    evidence_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{PERSISTENT}.evidence.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{PERSISTENT}.sources.id"), index=True
    )
    location: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Unit order within the source. Not the bbox: parser boxes jitter by ~1e-4 pt
    # between runs, so a box in the key would add duplicate places on re-ingest.
    position: Mapped[int] = mapped_column(Integer)
    bbox: Mapped[dict[str, float] | None] = mapped_column(JSONB)
    span: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    span_kind: Mapped[str | None] = mapped_column(Text)


class DailySpendRow(Base):
    """Money committed on one UTC day: finished runs' spend and failed runs' caps.

    Kept in `persistent`, not `session`, so closing or expiring a session never
    lowers the day's total. It holds totals only, no question or answer text.
    """

    __tablename__ = "daily_spend"
    __table_args__ = {"schema": PERSISTENT}

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    committed_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), default=Decimal(0), server_default="0"
    )


class RateHitRow(Base):
    """One request counted against a rate-limit bucket (ADR 0024). The bucket is a
    hash of the API key or client address, never the value itself. Rows older than the
    window are pruned on the next hit for that bucket."""

    __tablename__ = "rate_hits"
    __table_args__ = (
        Index("ix_rate_hits_bucket_at", "bucket", "at"),
        {"schema": PERSISTENT},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    bucket: Mapped[str] = mapped_column(String(64))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SessionRow(Base):
    """One user session. Its investigations, claims and trace are purged on close."""

    __tablename__ = "sessions"
    __table_args__ = {"schema": SESSION}

    id: Mapped[UUID] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InvestigationRow(Base):
    __tablename__ = "investigations"
    __table_args__ = {"schema": SESSION}

    id: Mapped[UUID] = mapped_column(primary_key=True)
    session_id: Mapped[UUID] = mapped_column(index=True)
    query: Mapped[str] = mapped_column(Text)
    query_type: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Run state, written as the run goes: the last finished graph node, the count
    # of nodes finished, and the result once the run ends.
    stage: Mapped[str | None] = mapped_column(Text)
    steps: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    answer: Mapped[str | None] = mapped_column(Text)
    answer_status: Mapped[str | None] = mapped_column(Text)
    gaps: Mapped[list[str] | None] = mapped_column(JSONB)
    # Claim ids of the answer's sentences, as strings, in body order.
    answer_claim_ids: Mapped[list[str] | None] = mapped_column(JSONB)
    answer_confidence: Mapped[str | None] = mapped_column(Text)
    spent_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    failure: Mapped[str | None] = mapped_column(Text)
    # The run's state while it waits for a person (ADR 0018). Cleared when it ends.
    review_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Set by a person to stop a running run at its next node boundary (task 7.5).
    cancel_requested: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    # What the person chose for this question: scope, review, low-cost and time gate.
    options: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # When the run ended (answered, failed, cancelled). Duration: this minus created_at.
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Live activity: each node start and finish as it happened, newest last, capped.
    activity: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)


class ClaimRow(Base):
    __tablename__ = "claims"
    __table_args__ = {"schema": SESSION}

    id: Mapped[UUID] = mapped_column(primary_key=True)
    investigation_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SESSION}.investigations.id", ondelete="CASCADE"), index=True
    )
    text: Mapped[str] = mapped_column(Text)
    claim_type: Mapped[str] = mapped_column(Text)
    temporal_scope: Mapped[dict[str, Any]] = mapped_column(JSONB)
    required_evidence: Mapped[dict[str, Any]] = mapped_column(JSONB)
    verification_status: Mapped[str] = mapped_column(Text)
    # A string default: inside this class `text` is the claim's text column.
    human_confirmed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )


class EvidenceRelationshipRow(Base):
    __tablename__ = "evidence_relationships"
    __table_args__ = {"schema": SESSION}

    # Composite key: one verdict per claim and evidence pair.
    claim_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SESSION}.claims.id", ondelete="CASCADE"), primary_key=True
    )
    evidence_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{PERSISTENT}.evidence.id"), primary_key=True
    )
    relationship_type: Mapped[str] = mapped_column(Text)
    explanation: Mapped[str] = mapped_column(Text)
    verification_method: Mapped[str] = mapped_column(Text)
    verification_status: Mapped[str] = mapped_column(Text)
    verifier_model: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str | None] = mapped_column(Text)
    span: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    span_kind: Mapped[str | None] = mapped_column(Text)


class TraceEventRow(Base):
    __tablename__ = "trace_events"
    __table_args__ = (
        UniqueConstraint("investigation_id", "sequence"),
        {"schema": SESSION},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    investigation_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SESSION}.investigations.id", ondelete="CASCADE"), index=True
    )
    sequence: Mapped[int] = mapped_column(Integer)
    stage: Mapped[str] = mapped_column(Text)
    decision: Mapped[dict[str, Any]] = mapped_column(JSONB)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(0))
    agent: Mapped[str | None] = mapped_column(Text)


class JobRow(Base):
    """One queued investigation run (ADR 0024). Holds identifiers and state only: no
    query, upload content or keys. Deleted with its investigation, so purge at close
    removes it too."""

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(
            "state IN ('queued', 'running', 'done', 'failed')", name="state_known"
        ),
        Index("ix_jobs_state_created", "state", "created_at"),
        {"schema": SESSION},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    investigation_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SESSION}.investigations.id", ondelete="CASCADE"),
        unique=True,
    )
    state: Mapped[str] = mapped_column(Text)
    # Retrieval scope for the run: "all" or one domain, as the API received it.
    source: Mapped[str] = mapped_column(Text, default="all", server_default="all")
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    lease_owner: Mapped[str | None] = mapped_column(Text)
    # Fencing token: every write by a worker must present the token it was given.
    lease_token: Mapped[UUID | None]
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    # A retried job is not claimed before this time (task 7.6). None: claimable now.
    not_before: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CheckpointRow(Base):
    """One LangGraph checkpoint: the run state after a finished node (ADR 0024, 7.4).
    Holds run data, so it is deleted with the investigation at purge."""

    __tablename__ = "checkpoints"
    __table_args__ = {"schema": SESSION}

    investigation_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SESSION}.investigations.id", ondelete="CASCADE"),
        primary_key=True,
    )
    checkpoint_ns: Mapped[str] = mapped_column(Text, primary_key=True)
    checkpoint_id: Mapped[str] = mapped_column(Text, primary_key=True)
    parent_id: Mapped[str | None] = mapped_column(Text)
    value_type: Mapped[str] = mapped_column(Text)
    value: Mapped[bytes] = mapped_column(LargeBinary)
    metadata_type: Mapped[str] = mapped_column(Text)
    metadata_bytes: Mapped[bytes] = mapped_column("metadata", LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CallCacheRow(Base):
    """A completed paid call's reply, per investigation (ADR 0024, 7.4). A re-run
    of a crashed node reads it back instead of paying again. Purged with the
    investigation."""

    __tablename__ = "call_cache"
    __table_args__ = {"schema": SESSION}

    investigation_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SESSION}.investigations.id", ondelete="CASCADE"),
        primary_key=True,
    )
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CheckpointWriteRow(Base):
    """A node's pending writes under one checkpoint. Deleted with the investigation."""

    __tablename__ = "checkpoint_writes"
    __table_args__ = {"schema": SESSION}

    investigation_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SESSION}.investigations.id", ondelete="CASCADE"),
        primary_key=True,
    )
    checkpoint_ns: Mapped[str] = mapped_column(Text, primary_key=True)
    checkpoint_id: Mapped[str] = mapped_column(Text, primary_key=True)
    task_id: Mapped[str] = mapped_column(Text, primary_key=True)
    idx: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel: Mapped[str] = mapped_column(Text)
    value_type: Mapped[str] = mapped_column(Text)
    value: Mapped[bytes] = mapped_column(LargeBinary)


class SessionUploadRow(Base):
    """An upload attached to one session. The bytes live in the blob store, once per
    content hash; this row is the session's reference to them. Purge at close deletes
    the rows, and the blob goes once no row refers to it."""

    __tablename__ = "session_uploads"
    __table_args__ = {"schema": SESSION}

    session_id: Mapped[UUID] = mapped_column(primary_key=True, index=True)
    sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    filename: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(16))
    size_bytes: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
