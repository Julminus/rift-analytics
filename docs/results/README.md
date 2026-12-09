# Measured results

Every number in the main README's Results table comes from a file here or from a command
below. All runs were on one Windows 11 PC, with Postgres 17.7 in Docker Desktop.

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
