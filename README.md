# rift-analytics

League of Legends pro-match analytics on [Oracle's Elixir](https://oracleselixir.com) data.
So far it has a PostgreSQL star schema, an idempotent loader for the yearly match CSVs,
five SQL analyses with an exploration notebook, a 15-minute win-probability model tracked
in MLflow, and a GraphQL API over all of it (FastAPI and Ariadne), all of which runs with
one `make stack` in Docker and was load-tested with Locust.

[![CI](https://github.com/Julminus/rift-analytics/actions/workflows/ci.yml/badge.svg)](https://github.com/Julminus/rift-analytics/actions/workflows/ci.yml)
![Python 3.11 | 3.12 | 3.13](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)
![PostgreSQL 17](https://img.shields.io/badge/postgres-17-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

> **Status:** session 5 of 6 (the data layer, SQL analytics, the model, the API, shipping
> it). The last session, an analyst's write-up, waits for real data. The real Oracle's Elixir files could not be
> downloaded while this was built: Google Drive answered "Quota exceeded" for every year
> tried. The numbers below come from a synthetic file in the same layout and from a 36-game
> extract of the real 2024 file. They describe the code, not League of Legends: the
notebook's charts, the query outputs and the model's scores below are synthetic too.

## Results

All measured on one Windows 11 PC (Postgres 17.7 in Docker Desktop), from
[`docs/results/load-s13.json`](docs/results/load-s13.json).

| What | Number |
|---|---|
| A year-sized synthetic file: 10,000 games, 120,000 CSV rows, 45 MB | loaded in **9.5 s** end to end (median of 3): 0.3 s to read, 0.9 s to validate and split, 8.3 s to write |
| Rows written | 20,000 `fact_game` + 100,000 `fact_player_game`, 73.8 MB of database |
| Loading the same file again | **8.80 s**, and every table's row count is unchanged (the script asserts it) |
| `COPY` instead of one `INSERT` per row | write step 17.37 s → 8.59 s on the same file, measured at `c24cddb` and `37a5794` (the "before" run is [`load-s13.json` at `c24cddb`](https://github.com/Julminus/rift-analytics/blob/c24cddb/docs/results/load-s13.json)) |
| The same write from a container on the compose network | 4.3 s, one run (about half the host time is Docker Desktop's port forwarding; see [`docs/results/README.md`](docs/results/README.md)) |
| A 36-game extract of the real 2024 file (432 rows; not in this repo) | all 36 games and 360 player rows loaded, none dropped; 4 player rows named "unknown player" load without a player key |
| Load test, API in Docker (4 workers), 100 Locust users, 60 s | **96.6 req/s, p50 24 ms, p95 120 ms**, 0 failures in 5,778 requests ([`locust-s17-100users-4workers_stats.csv`](docs/results/locust-s17-100users-4workers_stats.csv)) |
| The same with 1 worker | 50.7 req/s (saturated), p50 890 ms, p95 2.3 s, 0 failures in 3,030 |
| 20 users, 1 worker | 19.8 req/s, p50 22 ms, p95 95 ms, 0 failures in 1,186 |
| Tests | 133, against a real Postgres 17 (no SQLite stand-in), 98% branch coverage |

## The schema

```mermaid
erDiagram
    fact_game }o--|| dim_team : "team_key, opponent_team_key"
    fact_game }o--|| dim_league : league_key
    fact_game }o--o| dim_patch : patch_key
    fact_game }o--o| dim_champion : "ban1..ban5_champion_key"
    fact_player_game }o--|| fact_game : "gameid, side"
    fact_player_game }o--o| dim_player : player_key
    fact_player_game }o--|| dim_team : team_key
    fact_player_game }o--|| dim_champion : champion_key

    fact_game {
        text gameid PK
        text side PK "Blue or Red"
        bool result
        int golddiffat15
        int dragons
        int towers
        timestamp game_date
    }
    fact_player_game {
        text gameid PK
        smallint participantid PK "1-10"
        text position "top jng mid bot sup"
        int kills
        int golddiffat15
    }
    dim_team {
        int team_key PK
        text team_id UK
        text team_name
        timestamp last_seen
    }
    dim_player {
        int player_key PK
        text player_id UK
        text player_name
        timestamp last_seen
    }
    dim_patch {
        int patch_key PK
        text patch UK
        smallint major
        smallint minor
    }
    dim_league {
        int league_key PK
        text league_name UK
    }
    dim_champion {
        int champion_key PK
        text champion_name UK
    }
```

- **`fact_game`**: one row per team per game (grain: `gameid` + `side`). Both teams of a
  game are rows, so "blue-side win rate" or "a team's games" is a filter, not a `CASE` over
  `blue_*` and `red_*` columns. It holds the team's end-of-game stats (kills, objectives,
  gold, vision), its 10- and 15-minute state (gold, XP and CS, and their differences
  against the opponent) and its five bans.
- **`fact_player_game`**: one row per player per game (grain: `gameid` + `participantid`),
  with a foreign key to its team's `fact_game` row.
- **Dimensions**: an integer surrogate key plus the source's own id as a unique natural
  key, so a reload finds the existing row.

The tables are SQLAlchemy Core tables in
[`src/rift_analytics/schema.py`](src/rift_analytics/schema.py). The Alembic migration in
`src/rift_analytics/migrations/` creates them, and a test checks the two agree.

## SQL analytics

Five queries in [`src/rift_analytics/sql/`](src/rift_analytics/sql/), each a plain `.sql`
file with its reasoning in comments, so it reads and runs on its own in `psql`.
`rift-analytics query <name>` prints one (`--csv out.csv` writes all rows), and each has a
test that recounts its output from the raw CSV in plain pandas, on the synthetic data and
on edge cases it never produces (a game without a patch, a 0 gold difference, a league
with no comeback, empty buckets, an empty database).

| Query | What it answers | SQL it shows |
|---|---|---|
| [`champion_patch`](src/rift_analytics/sql/champion_patch.sql) | pick, ban and win rate and presence of each champion on each patch, ranked | CTEs, a `FULL JOIN`, bans unpivoted with `CROSS JOIN LATERAL (VALUES ...)`, `RANK() OVER (PARTITION BY patch)` |
| [`side_win_rates`](src/rift_analytics/sql/side_win_rates.sql) | blue-side win rate per league and overall, with a 95% Wilson interval | `GROUPING SETS`, `GROUPING()`, a `LATERAL` computed column |
| [`team_early_game`](src/rift_analytics/sql/team_early_game.sql) | each team's gold lead at 10 and 15, how often it's ahead, its win rate ahead and behind (the pooled "unknown team" key left out) | `FILTER (WHERE ...)` aggregates, `HAVING`, `PERCENT_RANK()` |
| [`comebacks`](src/rift_analytics/sql/comebacks.sql) | each league's comeback rate from 1,500+ gold down at 15, and its comebacks ranked by deficit | a `LEFT JOIN` that keeps leagues with no comeback, `ROW_NUMBER()` |
| [`gold_lead_win_rate`](src/rift_analytics/sql/gold_lead_win_rate.sql) | win rate by 15-minute gold difference in 1,000-gold buckets | bucketing with `floor`, open-ended outer buckets, `generate_series` so empty buckets are listed |

```text
$ uv run rift-analytics query side_win_rates     # on the 2,000-game synthetic file
     league  games  blue_wins  blue_win_rate  ci95_low  ci95_high
  FXL North    667        358         0.5367    0.4988     0.5743
  FXL South    667        338         0.5067    0.4689     0.5445
    FXL Cup    666        349         0.5240    0.4861     0.5617
All leagues   2000       1045         0.5225    0.5006     0.5443
```

[`notebooks/eda.ipynb`](notebooks/eda.ipynb) runs all five and charts four of them (side
intervals, win rate by gold lead, champion presence, team lead against win rate). Its saved
outputs come from that synthetic file and say so in their first cell, which checks what is
loaded; `make notebook` re-runs it on whatever the database holds.

## The win-probability model

Given a team's side and its gold, XP, CS and kill differences at 15 minutes, how likely is
it to win? `rift-analytics train` (or `make train`) fits a standardized logistic regression
and LightGBM on the older patches, chooses between them on validation patches inside the
training patches, scores both on the newest patches (at least 20% of the games, never
splitting a patch), logs each run to MLflow (a local SQLite store) with its calibration
plot and model file, and saves the chosen one to `models/win15.joblib`. The details, the choices and the limits are in
[`MODEL_CARD.md`](MODEL_CARD.md).

On the synthetic file (`fixture --games 2000 --seed 14`; 534 test games), logistic regression scores log loss 0.4745, Brier
0.1554 and ROC AUC 0.8562, against 0.6946 for always predicting the base rate; LightGBM
scores 0.4961, 0.1616 and 0.8453 ([`docs/results/model-s15.json`](docs/results/model-s15.json)).
That logistic regression wins says only that the generator is logistic in the gold lead.
The model needs the [model] extra (`uv sync` installs it with the dev tools); the loader's
Docker image doesn't carry it.

## The GraphQL API

`rift-analytics serve` (or `make serve`) starts it at `http://127.0.0.1:8000/graphql`; a
browser there gets Ariadne's GraphQL explorer, and `GET /health` reports the database and
the model. The schema is [`src/rift_analytics/schema.graphql`](src/rift_analytics/schema.graphql),
written first and served as is (Ariadne binds resolvers to it).

```graphql
{
  games(first: 2, league: "LCK") {
    nodes { id date patch winner { name }
            blue { team { name } goldDiffAt15 bans { name }
                   players { position champion { name } player { name } } } }
    pageInfo { hasNextPage endCursor }
  }
  championMeta(patch: "14.10", first: 5) { nodes { champion { name } presence winRate } }
  predictWinProbability(input: {side: RED, goldDiff15: 2000, xpDiff15: 1000,
                               csDiff15: 10, killDiff15: 2}) { probability model }
}
```

- **No N+1 queries.** Each request gets its own DataLoaders (teams, players, champions,
  leagues, patches, a game's two sides, a side's players, and a team's or a player's own
  games, paged with `row_number()` per owner), so nested fields are fetched in batches.
  Tests count the statements: a page of 2, 20 or 60 games with their teams, bans, players
  and champions costs at most 10 SELECTs, and 2 or 30 teams with their games cost the same.
- **A row budget per request.** Each query is charged, before it runs, the rows its keys
  and page size can return (100 for the aggregates, `championMeta` and `patches`); the
  query that would take a request past 20,000 rows is refused with "query too large" and
  doesn't run, though parts that ran before it may still return data. That bounds deep
  nesting and aliases, which GraphQL otherwise allows; `teams(first: 100) { games(first:
  100) }` (10,201 rows) fits.
- **Errors don't leak.** Errors from the API's own checks (a bad cursor, no model, a query
  too large) reach the client as written; a database error is logged and reported as
  "internal error", without its SQL, parameters or connection details. `/health` answers
  503 when the database is down; opening a connection and waiting for a free one each time
  out after 5 s, and a query after 10 s.
- **Cursor pagination** on every list (`first`, at most 100, and `after`). The cursor is an
  opaque offset: simple, but a load between two page requests can shift rows; keyset
  cursors would avoid that.
- **`championMeta` runs the same SQL** as the analyses
  ([`champion_patch.sql`](src/rift_analytics/sql/champion_patch.sql)), filtered to one patch.
  The filter sits outside the query's window function, so it computes every patch and
  keeps one; fine at this size, and the first thing to cache.
- **`predictWinProbability`** uses the model `rift-analytics train` saved (`models/`, or
  `RIFT_MODEL_PATH`); without one, that field returns an error and the rest of the API works.
- **Async all the way down:** SQLAlchemy's async engine on psycopg 3. On Windows, `serve`
  gives uvicorn a selector event loop, which psycopg's async mode needs.
- The API needs the `[api]` extra (`uv sync` installs it with the dev tools). Redis caching,
  listed as optional in the plan, is not built.

## The whole stack in Docker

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

**Load test** ([`loadtest/locustfile.py`](loadtest/locustfile.py)): each simulated user
waits 0.5 to 1.5 s between requests and mixes the queries a stats site would send: a page
of 20 games with teams, players and champions (40%), one game in detail (20%), a patch's
champion meta (20%), a prediction (10%) and the teams with their records (10%). A request
with GraphQL errors counts as failed. Locust runs on the compose network, so Docker
Desktop's port forwarding isn't measured. One worker saturated at about 50 requests a
second (GraphQL execution is Python on one core); 4 workers carried 100 users at their
think-time limit with a p95 of 120 ms. All of it ran on one Windows 11 PC, on the
2,000-game synthetic load; real data has more teams and players, so expect the nested
queries to cost more.

## Quickstart

Needs [uv](https://docs.astral.sh/uv/) and Docker.

```bash
uv sync
docker compose up -d --wait postgres     # Postgres 17 on 127.0.0.1:5433
uv run rift-analytics migrate            # create the star schema
uv run rift-analytics fetch 2026         # into data/raw/ (or: uv run rift-analytics fixture)
uv run rift-analytics load data/raw/2026_LoL_esports_match_data_from_OraclesElixir.csv
```

`load` prints one JSON line per file: games and rows written, every game or row it
dropped, by reason, and how many loaded games have fewer than 10 player rows. Run it
again on the same file and nothing changes.

If `fetch` reports Google Drive's download quota, download the year's CSV by hand from
<https://oracleselixir.com/tools/downloads> into `data/raw/`. `uv run rift-analytics fixture
--games 2000` writes a synthetic file in the same layout instead (fictional leagues, teams
and players).

Other commands: `make test` (needs `make db`; without it the Postgres tests skip),
`make lint`, `make typecheck`, `make measure`. Without uv, the CLI also runs in Docker:
`docker compose run --rm cli migrate`, then `docker compose run --rm cli load
/data/raw/<file>.csv` (in Git Bash, prefix it with `MSYS_NO_PATHCONV=1`).

## The data

Oracle's Elixir publishes one CSV per year of professional games from many leagues, 12 rows
per game: one per player (`participantid` 1-10) and one per team (100 for blue, 200 for
red). Since 2024 the files stop at 15 minutes; earlier years also have 20- and 25-minute
columns, which this schema doesn't load. About one game in ten is `partial`: it lacks the
timeline columns and sometimes player ids.

The data belongs to Oracle's Elixir (by Tim Sevenhuysen). This repository does not
redistribute it (`data/` is git-ignored); read the site's terms before you publish anything
built on it. The test fixture, `tests/fixtures/oe_sample.csv`, is synthetic: 24 made-up
games generated by `rift-analytics fixture --games 24`.

## How it works

1. **Read** ([`etl.read_csv`](src/rift_analytics/etl.py)): only the columns the schema
   uses. Ids, names and the patch are read as text, because as a number patch `14.10` would
   become `14.1` and sort before `14.2`. A file without one of the 12 required columns is
   refused; any missing metric column loads as null and is listed in the output.
2. **Validate and split** (`etl.prepare`, no database needed): rows without a `gameid`
   are dropped, and a repeated `gameid` + `participantid` keeps its last row. A game loads
   only with exactly one blue and one red team row, two different teams, a league and a
   date; any other game is dropped whole and counted under its reason. Player rows need a
   position, a whole participant id from 1 to 10 and a champion; each one that fails is
   dropped and counted, so a loaded game can have fewer than 10 players (the output counts
   those games). Oracle's Elixir's "unknown player" placeholder counts as no name, so
   unknown players don't merge into one.
3. **Load** (`etl.load`), in one transaction: insert new dimension values, update team and
   player names, delete the facts of every game in the file, the dropped ones included
   (the player rows go with them, `ON DELETE CASCADE`), and `COPY` the valid ones in again.
   A load that fails rolls back completely.

## Design decisions and trade-offs

- **Delete and reinsert per game, not an upsert of every column.** Re-running a file gives
  the same rows. A corrected file also removes rows the source dropped, which an upsert
  would keep, and a game the corrected file breaks is removed rather than left at its old
  version. Games not in the file are untouched, so yearly files can be loaded in any
  order. The cost is rewriting a file's games on every run (8.80 s for 10,000).
- **Names come from the latest game.** `dim_team` and `dim_player` keep a `last_seen` date,
  and an update only applies when the incoming game is at least as recent. A game with no
  name for the team keeps the name from an earlier game. Loading 2025
  after 2026 doesn't rename a team back to its old name. It is a type-1 dimension: the old
  name isn't kept.
- **A row without a source id is keyed by its name** (`name:<teamname>`). That keeps
  partial games. If the same player later gets an id, they become two `dim_player` rows.
  A player row with neither id nor name loads with a null `player_key`.
- **Bans are five foreign-key columns on `fact_game`**, not a bridge table: a game has at
  most five per team and nothing else describes a ban. Ban rates unpivot them with a
  `VALUES` list (planned for the SQL session).
- **`COPY`, through the same connection as the transaction.** psycopg's `executemany` sent
  100,000 player rows as 100,000 statements. `COPY` streams them (17.37 s → 8.59 s). The
  values are converted to nullable integer types first, because `COPY` rejects `12.0` for an
  integer column, which a plain pandas `map` produces once a value is missing.
- **The tests use real Postgres.** The loader relies on `ON CONFLICT`, `COPY`, `CASCADE` and
  CHECK constraints, which SQLite would only imitate. CI starts a Postgres 17 service and
  sets `RIFT_REQUIRE_POSTGRES=1`, so a broken database fails the build instead of skipping
  the tests.
- **The migrations ship inside the package**, so `rift-analytics migrate` works from an
  installed wheel or the Docker image without the source tree.

## Limits

- A `gameid` is trusted to name one game. Two different games with the same id, in one
  file or across years, overwrite each other without a warning.
- `dim_patch` keeps the patch as published: `14.1` and `14.01` would be two rows, and a
  patch that isn't `N.N` (such as `25.S1.1`) gets null `major` and `minor`, so it doesn't
  sort with the others. Both extracts used here only have `N.NN` patches.
- A team row with no team id and the name "unknown team" is kept, as one team keyed
  `name:unknown team`: dropping it would lose the whole game. Filter that key out of team
  statistics.
- A repeated `gameid` + `participantid` keeps its last copy before any check, so an
  invalid last copy replaces a valid earlier one (the last copy is taken as the
  correction).
- Not run on a full real year yet (see the status note).

## How this was built

[Claude Code](https://claude.com/claude-code), Anthropic's coding agent running Claude Opus,
wrote this repository from a written plan (not in the repository). Sessions S13 (the data
layer), S14 (SQL analytics), S15 (the model), S16 (the API) and S17 (the stack and the
load test) ran on 2026-12-09 and 10 in one Claude Code session started by hand in the evening, at the repository owner's request. Every commit carries a `Co-Authored-By: Claude Opus 5.5` trailer
and was made under the owner's git identity.

**What Claude wrote:** the code, the tests, the SQL, the notebook, the model and its card, the synthetic fixture
and its generator, the migration, the CI workflow, `compose.yaml`, the Dockerfile and this README.

**What checked it:** a fresh Opus reviewer read the finished code and found 14 issues
(1 high: one team row without a `gameid` made the whole file fail). A second fresh
reviewer read only the fixes and found 2 medium regressions in them (rows without a
participant id counted as duplicates of each other, and "unknown team" games dropped) and
4 low issues; 3 of the 4 low ones were fixed too, and the fourth is the last item under
[Limits](#limits). Each fix has a test that fails on the code before it. Before each commit, the staged files were exported to an empty folder,
installed from the lockfile and run through ruff, mypy (strict) and pytest against
Postgres (`scripts/verify_staged.sh`); CI runs the same on Python 3.11 to 3.13 and loads the
fixture twice through `docker compose`.

**What still needs a person:** loading a real Oracle's Elixir year (the download was
refused, see the status note), and reading the loader's dropped-row counts on it.

## What's next

1. Load a real Oracle's Elixir year, re-run the notebook, re-train the model and the load
   test.
2. An analyst's write-up from the real data: how much a 15-minute gold lead is worth, with
   the calibration charts.

## License

MIT for the code ([LICENSE](LICENSE)). The match data is Oracle's Elixir's and isn't
included.
