import pytest

from substantiate.storage.engine import to_sqlalchemy_url


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            "postgresql://u:p@localhost:5432/db",
            "postgresql+psycopg://u:p@localhost:5432/db",
        ),
        (
            "postgresql+psycopg://u:p@localhost/db",
            "postgresql+psycopg://u:p@localhost/db",
        ),
        (
            "postgres://u:p@localhost:5432/db",
            "postgresql+psycopg://u:p@localhost:5432/db",
        ),
        ("sqlite:///:memory:", "sqlite:///:memory:"),
    ],
)
def test_plain_postgres_url_uses_psycopg_driver(given: str, expected: str) -> None:
    assert to_sqlalchemy_url(given) == expected
