from sqlalchemy import Engine, create_engine


def to_sqlalchemy_url(url: str) -> str:
    """Select the psycopg 3 driver for a plain postgresql:// or postgres:// URL.

    SQLAlchemy would otherwise pick psycopg2, which the project does not install.
    SQLAlchemy 2 no longer accepts the bare postgres:// scheme, so it is mapped here.
    """
    for plain in ("postgresql://", "postgres://"):
        if url.startswith(plain):
            return "postgresql+psycopg://" + url.removeprefix(plain)
    return url


def make_engine(url: str) -> Engine:
    return create_engine(to_sqlalchemy_url(url))
