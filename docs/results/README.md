# Measured results

Every number in the main README's Results table and in [`../measurements.md`](../measurements.md) comes from a file here or from a command
below. All runs were on one Windows 11 PC, with Postgres 17.7 in Docker Desktop. The
pre-registered tests among them, with their verdicts and how their order was checked, are
listed in [`../preregistrations.md`](../preregistrations.md).

- `load-s13.json`: `make measure` (`scripts/measure_load.py`). It generates a 10,000-game
  synthetic file (seed 2026), then three times drops the `rift_measure` database's schema,
  migrates, loads the file and loads it again, asserting that the second load leaves every
  table's row count unchanged. It records the medians and every raw run.
- The "before `COPY`" numbers (17.37 s to write, 18.5 s end to end) are the same script's
  output for commit `c24cddb`, when the loader used `executemany`. That file is in this
  folder's history: `git show c24cddb:docs/results/load-s13.json`.
- The 4.3 s write from inside the compose network is one run of the CLI image on the same
  file: `rift-analytics fixture --games 10000 --seed 2026 --out data/raw/fixture-10k.csv`,
  then `docker compose run --rm cli load /data/raw/fixture-10k.csv` twice (4.27 s, then
  4.89 s for the reload). It was not repeated, so read it as a rough figure.
- `locust-s17_stats.csv`, `locust-s17-100users_stats.csv` and
  `locust-s17-100users-4workers_stats.csv`: Locust 2.48.0 in the compose network against the
  API container, on the 2,000-game synthetic load (`fixture --games 2000 --seed 14`), 60 s
  each, `loadtest/locustfile.py` as committed with them:
  - 20 users, 1 worker: `--users 20 --spawn-rate 5 --run-time 60s`;
  - 100 users, 1 worker: `--users 100 --spawn-rate 20 --run-time 60s`, given by hand to
    `docker compose run --rm locust -f /mnt/locust/locustfile.py --headless --host
    http://api:8000 ...` (compose.yaml's own command still had 20 users then);
  - 100 users, 4 workers (the API's `--workers 4`): the same command.
  `make loadtest` runs the last one (`USERS=` changes the users) and writes its CSVs to
  `loadtest/out/`, which is git-ignored, so a re-run doesn't overwrite these.

## Real data (session 6, 2026-12-11)

The input is Oracle's Elixir's `2026_LoL_esports_match_data_from_OraclesElixir.csv`,
downloaded on 11 December 2026 (79,962,118 bytes, SHA-256 starting `37833c6e53d61222`; 119,592 rows,
9,966 games from 44 leagues, 1 January to 6 December 2026, patches 15.24 to 16.23). The file isn't in the repository, and
Oracle's Elixir updates it every six hours, so a later download won't match byte for byte.

- `model-s18.json`: `rift-analytics train --out models --json docs/results/model-s18.json`
  on a fresh database with only that file loaded. `make stack FILE=<the file>` retrains it
  inside the container and prints the same metrics to four decimals. Re-written on
  2026-12-12 by the same command on the same database, when `train` gained the
  team-strength model: every earlier field is unchanged except `mlflow_run_ids`, and
  `team_strength` is new (logistic regression with and without the Elo difference on the
  2,085 rated test games).
- `predict-s18-teams.json`: the `withTeams` example in [`../graphql-api.md`](../graphql-api.md) (T1 on blue against Gen.G,
  every 15-minute difference even) and the same question without teams, sent once through
  the API's test client on that database with the model `train` saved on 2026-12-12.
  Re-sent on 2026-12-13 with the two teams' `elo` added, after `train` (the same command,
  `--out models/oe2026`, MLflow in the default `mlruns.db`) re-saved the model with team
  names: every field of `model-s18.json` except `mlflow_run_ids` came out the same, both
  `.joblib` files and `win15.json` byte for byte, and every rating and game count as
  before; the two predictions are unchanged.
- `analysis-s18.json` and `docs/img/s18-*.png` (except `s18-graphql.png`):
  `scripts/analysis_s18.py --json docs/results/analysis-s18.json --img docs/img` on the same
  database, after `model-s18.json` (it reads the calibration from it). The bootstrap is
  seeded, so a re-run on the same data writes the same file.
- `drift-s18f.json`: `uv run python scripts/drift_s18f.py --json docs/results/drift-s18f.json`
  on 2026-12-13, from the same CSV (no database; SHA-256 starting `37833c6e53d61222`, the
  same download) and `models/oe2026/win15.joblib`, as pre-registered in
  [`../prereg-s18f-drift.md`](../prereg-s18f-drift.md). The script first checks that the
  CSV path gives the database's games: the same 7,474 training and 2,312 held-out games, a
  re-fit identical to the saved model, and the saved test log loss (0.5031). Every draw is
  seeded, so a re-run writes the same file.
- `drift-s18h.json`: `uv run python scripts/drift_s18h.py --json docs/results/drift-s18h.json`
  on 2026-12-14, from the same CSV and model, as pre-registered in
  [`../prereg-s18h-drift-2025.md`](../prereg-s18h-drift-2025.md): the 16-rule grid on
  batches of 16.16–16.17, the selection, then the chosen rule on every break, on those
  batches and on batches of 16.18–16.23. Seeded; a re-run writes the
  same file.
- `drift-2025/`: `scripts/drift_2025.sh` as committed at `8ceb4e2`, run once on 2026-12-14
  from the repository root on the 2025 Oracle's Elixir file as downloaded (read with the
  2026 file) and `models/oe2026/win15.joblib` (sha256 as registered), as pre-registered in
  [`../prereg-s18h-drift-2025.md`](../prereg-s18h-drift-2025.md). One JSON per batch (the
  season, 12 months, 24 patches) and `exit-codes.txt`, committed unedited at `9fb2fae`;
  its [`README.md`](drift-2025/README.md) reads them against the registered rule.
- `calibration-s18i.json`: `uv run --no-sync python scripts/calibration_s18i.py --json
  docs/results/calibration-s18i.json` on 2026-12-14 on the same two files and model, as
  pre-registered in [`../prereg-s18i-calibration-2025.md`](../prereg-s18i-calibration-2025.md)
  (`054056f`). First run committed unedited at `7283fea`; a review then found a cluster
  bug, fixed at `425ff39`, and the re-run is committed unedited at `862401e` (interval ends
  moved by 0.002 or less, bootstrap noise from the reordered clusters; no reading changed).
  Read in [`calibration-s18i.md`](calibration-s18i.md). Seeded; a re-run on the same files
  writes the same file.
- `calibration-s18i-posthoc.json`: `uv run --no-sync python scripts/posthoc_s18i.py --json
  docs/results/calibration-s18i-posthoc.json` as committed at `65a8249`, on the same files,
  model, clusters, seeds and resamples; committed unedited at `3a48df6`. **Post hoc, not
  registered**: asked after S18i's result was seen. Seeded; a re-run writes the same file.
- `lec-s18n/lec-2025.json`: `uv run --no-sync python scripts/lec_s18n.py --year 2025 --json
  docs/results/lec-s18n/lec-2025.json` as committed at `596aea5`, on the 2025 file
  (sha256 checked by the script), run once on 2026-12-21 as pre-registered in
  [`../prereg-s18n-lec-2025.md`](../prereg-s18n-lec-2025.md) (same commit) and committed
  unedited at `38c4c68`. `lec-s18n/lec-2026-in-sample.json` is the same script with
  `--year 2026`, committed with the registration; its per-league tables equal
  `analysis-s18.json`'s. Read in [`lec-s18n/README.md`](lec-s18n/README.md). Seeded; a
  re-run writes the same file byte for byte (checked for both; the script refuses to write
  over an existing output, so re-run to another path).
- `s18-graphql.png`: a screenshot of the API's explorer (`rift-analytics serve` on that
  database and model) running one query.
- `locust-s18-real-100users-4workers_stats.csv`: `make loadtest` (100 users, 60 s, 4 API
  workers) against `make stack FILE=<the file>`, on a database holding only that file.
- The 8.65 s load is one `rift-analytics load` run from the host into an empty database
  (the loader's own `seconds`); it wasn't repeated.
