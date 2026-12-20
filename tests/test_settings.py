from pathlib import Path

import pytest
from pydantic import ValidationError

from substantiate.settings import Settings


def test_missing_database_url_raises_clear_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ValidationError, match="database_url"):
        Settings(_env_file=None)


def test_database_url_is_read_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    url = "postgresql://user:secret@localhost:5432/substantiate"
    monkeypatch.setenv("DATABASE_URL", url)

    assert Settings(_env_file=None).database_url == url


def test_env_file_with_unrelated_keys_still_loads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Importing litellm copies the project .env into os.environ, and environment
    # variables outrank the env file, so clear it for this test.
    monkeypatch.delenv("DATABASE_URL", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "DATABASE_URL=postgresql://user:pw@localhost/db\nOPENAI_API_KEY=placeholder\n"
    )

    assert Settings(_env_file=env_file).database_url.startswith("postgresql://")
