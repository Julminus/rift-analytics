from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError

from rift_analytics import db, etl

if sys.platform == "win32":
    # The API's async psycopg needs a selector loop; the test client makes its loop from the
    # policy (`rift-analytics serve` passes uvicorn a loop factory instead).
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

FIXTURE = Path(__file__).parent / "fixtures" / "oe_sample.csv"
# The compose.yaml Postgres creates rift_test on first start (docker/postgres-init.sql).
TEST_URL = os.environ.get(
    "RIFT_TEST_DATABASE_URL", "postgresql+psycopg://rift:rift@127.0.0.1:5433/rift_test"
)


@pytest.fixture
def sample() -> pd.DataFrame:
    return etl.read_csv(FIXTURE)


@pytest.fixture(scope="session")
def pg_url() -> str:
    try:
        with create_engine(TEST_URL).connect():
            pass
    except OperationalError as exc:
        # CI sets RIFT_REQUIRE_POSTGRES=1, so a broken service fails instead of skipping.
        if os.environ.get("RIFT_REQUIRE_POSTGRES") == "1":
            raise
        pytest.skip(f"no Postgres at {TEST_URL} (run `make db`): {exc.orig}")
    return TEST_URL


@pytest.fixture
def empty_db(pg_url: str) -> str:
    """A test database with nothing in it (not even alembic_version)."""
    engine = create_engine(pg_url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    engine.dispose()
    return pg_url


@pytest.fixture
def pg(empty_db: str) -> Iterator[Engine]:
    """A migrated, empty star schema."""
    db.migrate(empty_db)
    engine = create_engine(empty_db)
    yield engine
    engine.dispose()


def count(engine: Engine, table: str) -> int:
    with engine.connect() as conn:
        return int(conn.execute(text(f"select count(*) from {table}")).scalar_one())
