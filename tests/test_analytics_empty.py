"""The queries on an empty schema (kept apart from test_analytics.py, whose module-scoped
database the `pg` fixture would wipe)."""

from __future__ import annotations

import pytest
from sqlalchemy import Engine

from rift_analytics import analytics


@pytest.mark.postgres
def test_every_query_runs_on_an_empty_schema(pg: Engine) -> None:
    for name in analytics.QUERIES:
        assert analytics.run(pg, name).empty, name


def test_unknown_query() -> None:
    with pytest.raises(ValueError, match="no query 'nope'; there are: champion_patch"):
        analytics.sql("nope")
