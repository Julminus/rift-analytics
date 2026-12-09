"""The database connection and the Alembic migrations."""

from __future__ import annotations

import os
from importlib.resources import files

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine

# The compose.yaml Postgres. Port 5433 on the host, so a local Postgres on 5432 can stay.
DEFAULT_URL = "postgresql+psycopg://rift:rift@127.0.0.1:5433/rift"


def database_url() -> str:
    return os.environ.get("RIFT_DATABASE_URL") or DEFAULT_URL


def engine(url: str | None = None) -> Engine:
    return create_engine(url or database_url())


def alembic_config(url: str | None = None) -> Config:
    """The migrations ship inside the package, so an installed wheel can run them."""
    cfg = Config()
    cfg.set_main_option("script_location", str(files("rift_analytics") / "migrations"))
    cfg.set_main_option("sqlalchemy.url", (url or database_url()).replace("%", "%%"))
    return cfg


def migrate(url: str | None = None, revision: str = "head") -> None:
    command.upgrade(alembic_config(url), revision)


def downgrade(url: str | None = None, revision: str = "base") -> None:
    command.downgrade(alembic_config(url), revision)
