# The whole stack in Docker, and the load test

Moved from the [README](../README.md#quickstart), which has the short version.

```bash
mkdir -p data/raw loadtest/out   # on Linux, so these folders are yours, not root's
make stack       # Postgres, the MLflow server (:5000), a synthetic file loaded, the model trained, the API (:8000)
make loadtest    # 60 s of Locust, 100 users (USERS=...), from inside the compose network
```

`make stack` runs the steps in `compose.yaml`'s header: start Postgres and the MLflow
server, migrate, load a file, train the model (it logs to the MLflow server, which keeps the
runs and their artifacts, so the UI at http://127.0.0.1:5000 shows the model files and
calibration plots), then (re)start the API with 4 workers, which loads the model at start.
For real data, put the year's CSV in `data/raw/` and run `make stack
FILE=<file>.csv` on a fresh database (`docker compose down -v` first if the synthetic file
is loaded: the loader never deletes games that aren't in the file it loads). One image serves the CLI
and the API (1.02 GB, most of it scikit-learn, LightGBM and pandas). CI runs the same stack
and queries it.

**Load test** ([`loadtest/locustfile.py`](../loadtest/locustfile.py)): each simulated user
waits 0.5 to 1.5 s between requests and mixes the queries a stats site would send: a page
of 20 games with teams, players and champions (40%), one game in detail (20%), a patch's
champion meta (20%), a prediction (10%) and the teams with their records (10%). A request
with GraphQL errors counts as failed. Locust runs on the compose network, so Docker
Desktop's port forwarding isn't measured. One worker saturated at about 50 requests a
second (GraphQL execution is Python on one core); 4 workers carried 100 users at their
think-time limit with a p95 of 120 ms. All of it ran on one Windows 11 PC. On the 2026 file
(9,966 games) the same test gave 95.8 req/s, p50 33 ms and p95 140 ms against the synthetic
load's 24 and 120 ms: more teams, players and champions cost the nested queries about 10 to
20 ms.
