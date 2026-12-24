from decimal import Decimal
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


def test_short_api_key_is_refused_without_echoing_it() -> None:
    settings = Settings(
        _env_file=None,
        database_url="postgresql://u:p@localhost/substantiate",
        api_keys="short-secret-key",
    )

    with pytest.raises(ValueError, match="at least 32 characters") as error:
        settings.key_set()
    assert "short-secret-key" not in str(error.value)


def test_long_api_keys_are_read_as_a_set() -> None:
    key_a, key_b = "a" * 32, "b" * 40
    settings = Settings(
        _env_file=None,
        database_url="postgresql://u:p@localhost/substantiate",
        api_keys=f" {key_a} , {key_b} ,",
    )

    assert settings.key_set() == frozenset({key_a, key_b})


def test_demo_mode_refuses_a_question_cap_above_the_demo_limit() -> None:
    with pytest.raises(ValidationError, match="DEMO_MODE"):
        Settings(
            _env_file=None,
            database_url="postgresql://u:p@localhost/substantiate",
            demo_mode=True,
            investigation_cost_cap_usd=Decimal("0.50"),
        )


def test_demo_mode_accepts_a_small_question_cap() -> None:
    settings = Settings(
        _env_file=None,
        database_url="postgresql://u:p@localhost/substantiate",
        demo_mode=True,
        investigation_cost_cap_usd=Decimal("0.10"),
    )

    assert settings.demo_mode is True
