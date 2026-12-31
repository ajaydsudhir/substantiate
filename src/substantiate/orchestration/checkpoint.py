"""Postgres checkpoints for LangGraph, so a restarted run resumes at its last finished
node (ADR 0024, task 7.4).

LangGraph saves a checkpoint after every node. This saver keeps those checkpoints in
the `session` schema, keyed by investigation. Values go through the snapshot codec,
which refuses types outside its allowlist on write and on read. Rows are deleted with
their investigation, so purge removes them.

Resume: a graph invoked with the same thread id and no input continues from the latest
checkpoint. Nodes that finished before a crash do not run again, so they do not spend
again. The node that was running at the crash runs again; its spend is reserved against
the run cap before the call.
"""

import json
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    get_checkpoint_metadata,
)
from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from substantiate.orchestration.snapshot import decode, encode
from substantiate.storage.orm import CheckpointRow, CheckpointWriteRow

SNAPSHOT = "snapshot"


class SnapshotSerde:
    """LangGraph serializer that uses the snapshot codec (JSON, allowlisted types)."""

    def dumps_typed(self, obj: Any) -> tuple[str, bytes]:
        return SNAPSHOT, json.dumps(encode(obj), separators=(",", ":")).encode()

    def loads_typed(self, data: tuple[str, bytes]) -> Any:
        kind, payload = data
        if kind != SNAPSHOT:
            raise ValueError(f"unknown checkpoint encoding: {kind}")
        return decode(json.loads(payload))


def _thread(config: RunnableConfig) -> tuple[UUID, str, str | None]:
    """(investigation id, checkpoint namespace, checkpoint id) from a config."""
    configurable = config.get("configurable") or {}
    thread_id = configurable.get("thread_id")
    if thread_id is None:
        raise ValueError("checkpoint config needs a thread_id (the investigation id)")
    return (
        UUID(str(thread_id)),
        str(configurable.get("checkpoint_ns", "")),
        configurable.get("checkpoint_id"),
    )


class PostgresCheckpointSaver(BaseCheckpointSaver[str]):
    def __init__(self, engine: Engine) -> None:
        super().__init__(serde=SnapshotSerde())
        self._engine = engine

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        investigation_id, ns, parent_id = _thread(config)
        value_type, value = self.serde.dumps_typed(checkpoint)
        meta_type, meta = self.serde.dumps_typed(
            get_checkpoint_metadata(config, metadata)
        )
        with Session(self._engine) as db:
            db.add(
                CheckpointRow(
                    investigation_id=investigation_id,
                    checkpoint_ns=ns,
                    checkpoint_id=checkpoint["id"],
                    parent_id=parent_id,
                    value_type=value_type,
                    value=value,
                    metadata_type=meta_type,
                    metadata_bytes=meta,
                    created_at=datetime.now(UTC),
                )
            )
            db.commit()
        return {
            "configurable": {
                "thread_id": str(investigation_id),
                "checkpoint_ns": ns,
                "checkpoint_id": checkpoint["id"],
            }
        }

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        investigation_id, ns, checkpoint_id = _thread(config)
        if checkpoint_id is None:
            raise ValueError("writes need a checkpoint_id in the config")
        rows = []
        for idx, (channel, value) in enumerate(writes):
            value_type, payload = self.serde.dumps_typed(value)
            rows.append(
                {
                    "investigation_id": investigation_id,
                    "checkpoint_ns": ns,
                    "checkpoint_id": checkpoint_id,
                    "task_id": task_id,
                    "idx": idx,
                    "channel": channel,
                    "value_type": value_type,
                    "value": payload,
                }
            )
        if not rows:
            return
        with Session(self._engine) as db:
            # A task that is retried writes the same keys again: keep the first copy.
            db.execute(insert(CheckpointWriteRow).values(rows).on_conflict_do_nothing())
            db.commit()

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        investigation_id, ns, checkpoint_id = _thread(config)
        with Session(self._engine) as db:
            query = select(CheckpointRow).where(
                CheckpointRow.investigation_id == investigation_id,
                CheckpointRow.checkpoint_ns == ns,
            )
            if checkpoint_id is not None:
                query = query.where(CheckpointRow.checkpoint_id == checkpoint_id)
            row = db.scalars(
                query.order_by(
                    CheckpointRow.created_at.desc(), CheckpointRow.checkpoint_id.desc()
                ).limit(1)
            ).first()
            if row is None:
                return None
            return self._tuple(db, row)

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        if config is None:
            return
        investigation_id, ns, _ = _thread(config)
        with Session(self._engine) as db:
            query = (
                select(CheckpointRow)
                .where(
                    CheckpointRow.investigation_id == investigation_id,
                    CheckpointRow.checkpoint_ns == ns,
                )
                .order_by(
                    CheckpointRow.created_at.desc(), CheckpointRow.checkpoint_id.desc()
                )
            )
            if limit is not None:
                query = query.limit(limit)
            for row in db.scalars(query).all():
                yield self._tuple(db, row)

    def _tuple(self, db: Session, row: CheckpointRow) -> CheckpointTuple:
        writes = db.scalars(
            select(CheckpointWriteRow)
            .where(
                CheckpointWriteRow.investigation_id == row.investigation_id,
                CheckpointWriteRow.checkpoint_ns == row.checkpoint_ns,
                CheckpointWriteRow.checkpoint_id == row.checkpoint_id,
            )
            .order_by(CheckpointWriteRow.task_id, CheckpointWriteRow.idx)
        ).all()
        config: RunnableConfig = {
            "configurable": {
                "thread_id": str(row.investigation_id),
                "checkpoint_ns": row.checkpoint_ns,
                "checkpoint_id": row.checkpoint_id,
            }
        }
        parent: RunnableConfig | None = None
        if row.parent_id is not None:
            parent = {
                "configurable": {
                    "thread_id": str(row.investigation_id),
                    "checkpoint_ns": row.checkpoint_ns,
                    "checkpoint_id": row.parent_id,
                }
            }
        return CheckpointTuple(
            config=config,
            checkpoint=self.serde.loads_typed((row.value_type, row.value)),
            metadata=self.serde.loads_typed((row.metadata_type, row.metadata_bytes)),
            parent_config=parent,
            pending_writes=[
                (w.task_id, w.channel, self.serde.loads_typed((w.value_type, w.value)))
                for w in writes
            ],
        )
