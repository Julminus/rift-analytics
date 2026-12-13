"""rift-analytics: get Oracle's Elixir data and load it into the Postgres star schema."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

import psycopg
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from rift_analytics import analytics, db, etl, fixture
from rift_analytics.oracles_elixir import DRIVE_IDS, FetchError, fetch_year

DEFAULT_RAW = Path("data/raw")


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "fetch":
            for year in args.years:
                print(f"wrote {fetch_year(year, args.out)}")
        elif args.command == "fixture":
            n = fixture.write_csv(args.out, args.games, args.seed)
            print(f"wrote {n} rows ({args.games} games) to {args.out}")
        elif args.command == "migrate":
            db.migrate(args.database_url)
            print("schema is at the latest migration")
        elif args.command == "load":
            engine = db.engine(args.database_url)
            for path in args.paths:
                result = etl.load(engine, etl.prepare(etl.read_csv(path)))
                print(json.dumps({"file": path.name, **asdict(result)}))
        elif args.command == "train":
            try:  # model imports every package of the [model] extra when it loads
                from rift_analytics import model
            except ImportError as exc:
                print(f"error: {exc} (train needs the [model] extra: `uv sync`)", file=sys.stderr)
                return 1

            trained = model.train(
                db.engine(args.database_url), args.out, args.test_share, args.tracking_uri
            )
            report = json.dumps(model.result_json(trained), indent=2, default=str)
            if args.json:
                args.json.parent.mkdir(parents=True, exist_ok=True)
                args.json.write_text(report + "\n", encoding="utf-8", newline="\n")
            keys = ("log_loss", "brier", "roc_auc")
            scores = {n: {k: m[k] for k in keys} for n, m in trained.models.items()}
            print(
                json.dumps({"test_games": trained.test_games, "chosen": trained.chosen, **scores})
            )
        elif args.command == "drift":
            try:
                import joblib

                from rift_analytics import drift, model
            except ImportError as exc:
                print(f"error: {exc} (drift needs the [model] extra: `uv sync`)", file=sys.stderr)
                return 1

            meta = json.loads(args.model.with_suffix(".json").read_text(encoding="utf-8"))
            if "trained_on_patches" not in meta:
                raise ValueError(f"{args.model.with_suffix('.json')} lacks trained_on_patches")
            if args.csv:
                games = model.games_from_csv(args.csv)
            else:
                games = model.load_games(db.engine(args.database_url))
            reference, batch = drift.split(
                games, meta["trained_on_patches"], args.patch, args.since, args.until
            )
            found = drift.check(joblib.load(args.model), reference, batch, rule=args.rule)
            print(json.dumps(found, indent=2))
            if found["alert"]:
                return 3
            if found["verdict"] == "too few games":
                return 4
        elif args.command == "serve":
            try:
                import uvicorn

                import rift_analytics.api  # noqa: F401 (fail here if the extra is missing)
            except ImportError as exc:
                print(f"error: {exc} (serve needs the [api] extra: `uv sync`)", file=sys.stderr)
                return 1
            # Each worker process builds its own app, from the environment.
            if args.database_url:
                os.environ["RIFT_DATABASE_URL"] = args.database_url
            if args.model:
                os.environ["RIFT_MODEL_PATH"] = str(args.model)
            uvicorn.run(
                "rift_analytics.api:create_app",
                factory=True,
                host=args.host,
                port=args.port,
                workers=args.workers,
                # psycopg's async mode needs a selector loop; uvicorn picks Proactor on Windows.
                loop="asyncio:SelectorEventLoop",
            )
        elif args.command == "query":
            df = analytics.run(db.engine(args.database_url), args.name)
            if args.csv:
                df.to_csv(args.csv, index=False)
                print(f"wrote {len(df)} rows to {args.csv}")
            else:
                print(df.to_string(index=False, max_rows=args.rows))
    except (FetchError, ValueError, OSError, SQLAlchemyError, psycopg.Error) as exc:
        # etl.LoadError is a ValueError; COPY runs on the raw psycopg connection.
        hint = ""
        if isinstance(exc, OperationalError | psycopg.OperationalError):
            hint = " (is Postgres up? `make db`)"
        elif isinstance(getattr(exc, "orig", exc), psycopg.errors.UndefinedTable):
            hint = " (run `rift-analytics migrate` first)"
        print(f"error: {exc}{hint}", file=sys.stderr)
        return 1
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rift-analytics", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    url_help = "SQLAlchemy URL (default: $RIFT_DATABASE_URL, else the compose.yaml Postgres)"

    p = sub.add_parser("fetch", help="download yearly Oracle's Elixir CSVs into data/raw")
    p.add_argument("years", nargs="+", type=int, choices=sorted(DRIVE_IDS), metavar="YEAR")
    p.add_argument("--out", type=Path, default=DEFAULT_RAW)

    p = sub.add_parser("fixture", help="write a synthetic CSV in the Oracle's Elixir layout")
    p.add_argument("--games", type=int, default=200)
    p.add_argument("--seed", type=int, default=13)
    p.add_argument("--out", type=Path, default=DEFAULT_RAW / "fixture.csv")

    p = sub.add_parser("migrate", help="create or upgrade the star schema (alembic upgrade head)")
    p.add_argument("--database-url", help=url_help)

    p = sub.add_parser("load", help="load CSVs into the star schema (re-runnable)")
    p.add_argument("paths", nargs="+", type=Path)
    p.add_argument("--database-url", help=url_help)

    p = sub.add_parser("train", help="fit the 15-minute win-probability models (needs [model])")
    p.add_argument("--out", type=Path, default=Path("models"), help="where the model goes")
    p.add_argument("--test-share", type=float, default=0.2, help="newest patches held out")
    p.add_argument(
        "--tracking-uri",
        default="sqlite:///mlruns.db",
        help="MLflow tracking URI (default: sqlite:///mlruns.db, here)",
    )
    p.add_argument("--json", type=Path, help="also write the full result (calibration too)")
    p.add_argument("--database-url", help=url_help)

    p = sub.add_parser(
        "drift",
        help="check newer games for drift; exit 3 on an alert, 4 if too few (needs [model])",
        description="Feature and performance drift of a batch of games against the model's "
        "training patches, with a pre-registered alert rule (v1: docs/prereg-s18f-drift.md, v2: "
        "docs/prereg-s18h-drift-2025.md). Prints a JSON "
        "report; exits 3 when it alerts and 4 when the batch is too small to judge. The batch "
        "is every game outside the training patches, narrowed by --patch, --since and --until.",
    )
    p.add_argument(
        "--model",
        type=Path,
        default=Path("models/win15.joblib"),
        help="default models/win15.joblib; the .json beside it names its training patches",
    )
    p.add_argument("--patch", nargs="+", help="only these patches")
    p.add_argument("--since", help="only games on or after this date (YYYY-MM-DD)")
    p.add_argument("--until", help="only games before this date (YYYY-MM-DD)")
    p.add_argument("--csv", type=Path, nargs="+", help="read these CSVs instead of the database")
    p.add_argument(
        "--rule",
        choices=["v1", "v2"],
        default="v1",
        help="alert rule: v1 (S18f, default) or v2 (S18h: fewer false alarms, needs more games)",
    )
    p.add_argument("--database-url", help=url_help)

    p = sub.add_parser("serve", help="run the GraphQL API (needs [api]); /graphql and /health")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--workers", type=int, default=1, help="processes (default 1)")
    p.add_argument("--model", type=Path, help="default: $RIFT_MODEL_PATH, else models/win15.joblib")
    p.add_argument("--database-url", help=url_help)

    p = sub.add_parser("query", help="run one of the SQL analytics (src/rift_analytics/sql/)")
    p.add_argument("name", choices=analytics.QUERIES)
    p.add_argument("--csv", type=Path, help="write all rows to this CSV instead of printing")
    p.add_argument("--rows", type=int, default=40, help="rows to print (default 40)")
    p.add_argument("--database-url", help=url_help)
    return parser


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
