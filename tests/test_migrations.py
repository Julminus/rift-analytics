from __future__ import annotations

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from rift_analytics import db
from rift_analytics.schema import metadata

pytestmark = pytest.mark.postgres

TABLES = {
    "dim_champion", "dim_league", "dim_patch", "dim_player", "dim_team",
    "fact_game", "fact_player_game",
}  # fmt: skip


def test_migrations_build_exactly_the_schema_in_code(empty_db: str) -> None:
    db.migrate(empty_db)
    engine = create_engine(empty_db)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), metadata)
    engine.dispose()
    assert diff == [], "schema.py and the migrations disagree: add a migration"


def test_upgrade_then_downgrade(empty_db: str) -> None:
    db.migrate(empty_db)
    engine = create_engine(empty_db)
    assert set(inspect(engine).get_table_names()) == TABLES | {"alembic_version"}
    db.downgrade(empty_db)
    assert set(inspect(engine).get_table_names()) == {"alembic_version"}
    db.migrate(empty_db)  # and back up again
    assert set(inspect(engine).get_table_names()) == TABLES | {"alembic_version"}
    engine.dispose()


def test_database_url_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RIFT_DATABASE_URL", raising=False)
    assert db.database_url() == db.DEFAULT_URL
    monkeypatch.setenv("RIFT_DATABASE_URL", "postgresql+psycopg://u:p%40ss@h/d")
    assert db.database_url() == "postgresql+psycopg://u:p%40ss@h/d"
    # Alembic's config parser would read '%' as interpolation without the escape.
    assert (
        db.alembic_config().get_main_option("sqlalchemy.url") == "postgresql+psycopg://u:p%40ss@h/d"
    )
