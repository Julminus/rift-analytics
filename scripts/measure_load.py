"""Time the load of a year-sized synthetic file, first into an empty schema, then again.

Uses its own database, rift_measure, on the server RIFT_DATABASE_URL points at (default:
the compose.yaml Postgres), and drops its schema before each repeat. Writes the medians
and every raw timing as JSON:

    uv run python scripts/measure_load.py --out docs/results/load-s13.json
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import tempfile
import time
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url

from rift_analytics import __version__, db, etl, fixture

TABLES = (
    "dim_league", "dim_patch", "dim_team", "dim_player", "dim_champion",
    "fact_game", "fact_player_game",
)  # fmt: skip


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=10_000, help="about one real year")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    server = make_url(db.database_url())
    url = server.set(database="rift_measure").render_as_string(hide_password=False)
    admin = create_engine(server, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        if not conn.execute(
            text("select 1 from pg_database where datname = 'rift_measure'")
        ).first():
            conn.execute(text("create database rift_measure"))
        pg_version = conn.execute(text("show server_version")).scalar_one()
    admin.dispose()

    with tempfile.TemporaryDirectory() as tmp:
        csv_path = Path(tmp) / "year.csv"
        t = time.perf_counter()
        rows = fixture.write_csv(csv_path, args.games, seed=2026)
        generate_s = time.perf_counter() - t
        size_mb = csv_path.stat().st_size / 1e6

        runs: list[dict[str, Any]] = []
        for _ in range(args.repeats):
            engine = create_engine(url)
            with engine.begin() as conn:
                conn.execute(text("drop schema public cascade; create schema public"))
            db.migrate(url)
            t = time.perf_counter()
            df = etl.read_csv(csv_path)
            read_s = time.perf_counter() - t
            t = time.perf_counter()
            prepared = etl.prepare(df)
            prepare_s = time.perf_counter() - t
            first = etl.load(engine, prepared)
            counts = _counts(engine)
            again = etl.load(engine, etl.prepare(etl.read_csv(csv_path)))
            assert _counts(engine) == counts, "a reload changed the row counts"
            runs.append(
                {
                    "read_s": round(read_s, 2),
                    "prepare_s": round(prepare_s, 2),
                    "load_s": first.seconds,
                    "reload_s": again.seconds,
                    "counts": counts,
                }
            )
            with engine.connect() as conn:
                size = conn.execute(text("select pg_database_size(current_database())"))
                db_mb = size.scalar_one() / 1e6
            engine.dispose()

    steps = ("read_s", "prepare_s", "load_s", "reload_s")
    med = {k: statistics.median(r[k] for r in runs) for k in steps}
    end_to_end = med["read_s"] + med["prepare_s"] + med["load_s"]
    result = {
        "what": "synthetic Oracle's Elixir-layout file, loaded into an empty migrated schema, "
        "then reloaded",
        "rift_analytics": __version__,
        "games": args.games,
        "csv_rows": rows,
        "csv_mb": round(size_mb, 1),
        "generate_s": round(generate_s, 2),
        "repeats": args.repeats,
        "median": {k: round(v, 2) for k, v in med.items()},
        "end_to_end_s": round(end_to_end, 2),
        "csv_rows_per_s": round(rows / end_to_end),
        "counts": runs[0]["counts"],
        "database_mb": round(db_mb, 1),
        "runs": runs,
        "machine": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "cpus": os.cpu_count(),
            "python": platform.python_version(),
            "postgres": pg_version,
        },
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    shown = ("games", "csv_rows", "median", "end_to_end_s", "csv_rows_per_s", "database_mb")
    print(json.dumps({k: result[k] for k in shown}))


def _counts(engine: Engine) -> dict[str, int]:
    with engine.connect() as conn:
        return {t: conn.execute(text(f"select count(*) from {t}")).scalar_one() for t in TABLES}


if __name__ == "__main__":
    main()
