"""Run the SQL analytics in src/rift_analytics/sql/ and get DataFrames back.

Each query is a plain .sql file with its reasoning in comments, so it reads (and runs in
psql) on its own; this module only finds and runs them.
"""

from __future__ import annotations

from importlib.resources import files

import pandas as pd
from sqlalchemy import Engine, text

SQL_DIR = files("rift_analytics") / "sql"
QUERIES = tuple(sorted(p.name[:-4] for p in SQL_DIR.iterdir() if p.name.endswith(".sql")))


def sql(name: str) -> str:
    if name not in QUERIES:
        raise ValueError(f"no query {name!r}; there are: {', '.join(QUERIES)}")
    return (SQL_DIR / f"{name}.sql").read_text(encoding="utf-8")


def run(engine: Engine, name: str) -> pd.DataFrame:
    with engine.connect() as conn:
        return pd.read_sql_query(text(sql(name)), conn)
