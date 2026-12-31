from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Engine, inspect

from substantiate.storage.orm import Base

PERSISTENT_TABLES = {
    "sources",
    "evidence",
    "evidence_occurrences",
    "daily_spend",
    "rate_hits",
}
SESSION_TABLES = {
    "sessions",
    "investigations",
    "claims",
    "evidence_relationships",
    "trace_events",
    "session_uploads",
    "jobs",
    "checkpoints",
    "checkpoint_writes",
    "call_cache",
}


def _tables(engine: Engine, schema: str) -> set[str]:
    return set(inspect(engine).get_table_names(schema=schema))


def test_upgrade_creates_both_schemas_and_downgrade_removes_them(
    fresh_engine: Engine, alembic_config: Config
) -> None:
    command.upgrade(alembic_config, "head")
    assert _tables(fresh_engine, "persistent") == PERSISTENT_TABLES
    assert _tables(fresh_engine, "session") == SESSION_TABLES

    command.downgrade(alembic_config, "base")
    assert _tables(fresh_engine, "persistent") == set()
    assert _tables(fresh_engine, "session") == set()

    # Upgrading again after a downgrade must work.
    command.upgrade(alembic_config, "head")
    assert _tables(fresh_engine, "persistent") == PERSISTENT_TABLES


def test_migrations_match_the_orm_models(migrated_engine: Engine) -> None:
    """Catches drift: a model changed without a new migration, or the reverse."""
    with migrated_engine.connect() as conn:
        context = MigrationContext.configure(conn, opts={"include_schemas": True})
        differences = compare_metadata(context, Base.metadata)

    assert differences == []
