import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, text

from substantiate.storage.engine import make_engine

ENV_VAR = "SUBSTANTIATE_TEST_DATABASE_URL"
REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def test_url() -> str:
    """Database for destructive tests.

    Skipped unless SUBSTANTIATE_TEST_DATABASE_URL is set. Refuses any database
    whose name lacks "test", so a development database is never reset.
    """
    url = os.environ.get(ENV_VAR)
    if not url:
        pytest.skip(f"{ENV_VAR} not set; start the test database to run these")
    name = make_engine(url).url.database or ""
    if "test" not in name.lower():
        pytest.exit(f"{ENV_VAR} must point at a database whose name contains 'test'")
    return url


@pytest.fixture
def fresh_engine(test_url: str) -> Iterator[Engine]:
    """Engine on a database reset to the state docker/01-init.sql creates."""
    engine = make_engine(test_url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS persistent CASCADE"))
        conn.execute(text("DROP SCHEMA IF EXISTS session CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS public.alembic_version"))
        conn.execute(text("CREATE SCHEMA persistent"))
        conn.execute(text("CREATE SCHEMA session"))
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    yield engine
    engine.dispose()


@pytest.fixture
def alembic_config(test_url: str) -> Config:
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "migrations"))
    # Escape % for configparser; the URL comes from the test environment.
    cfg.set_main_option("sqlalchemy.url", test_url.replace("%", "%%"))
    return cfg


@pytest.fixture
def migrated_engine(fresh_engine: Engine, alembic_config: Config) -> Engine:
    command.upgrade(alembic_config, "head")
    return fresh_engine
