# rift-analytics

League of Legends pro-match analytics on the 2026 season ([Oracle's Elixir](https://oracleselixir.com),
9,966 games): a PostgreSQL star schema, an idempotent loader for the yearly match CSVs, five
SQL analyses with an exploration notebook, a 15-minute win-probability model tracked in
MLflow, and a GraphQL API over all of it (FastAPI and Ariadne), all of which runs with one
`make stack` in Docker and was load-tested with Locust. [`ANALYSIS.md`](ANALYSIS.md) asks
what a 15-minute gold lead is worth, league by league: no evidence a lead's value differs across the
18 leagues with at least 250 games (p = 0.27), but LEC's higher comeback rate, noticed in 2026,
held on 2025 in a pre-registered test. Claude Code wrote the code, the tests,
ANALYSIS.md and this README ([How this was built](#how-this-was-built)).

[![CI](https://github.com/Julminus/rift-analytics/actions/workflows/ci.yml/badge.svg)](https://github.com/Julminus/rift-analytics/actions/workflows/ci.yml)
![Python 3.11 | 3.12 | 3.13](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)
![PostgreSQL 17](https://img.shields.io/badge/postgres-17-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

![Win rate by gold difference at 15 minutes, 2026](docs/img/s18-gold-lead.png)

| On the real 2026 data | | Source |
|---|---|---|
| Load | 119,592 CSV rows in **8.65 s** (one run), 0 dropped | [Results](#results) |
| Win probability at 15:00, on the 2,312 games of the newest patches, never seen in training | **ROC AUC 0.830**, log loss 0.503 (always predicting the base rate: 0.690) | [`model-s18.json`](docs/results/model-s18.json) |
| What a gold lead is worth (an association, not the effect of a play) | every 1,000 gold multiplies the odds of winning by **1.75**; +1,520 gold turns a coin flip into a 70% favourite | [2026 season](#what-the-2026-season-says) |
| API under load, 4 workers, one 60 s run | 100 Locust users, each waiting 0.5 to 1.5 s between requests: **95.8 req/s**, about what that think time allows, p95 140 ms, 0 failures in 5,722 requests | [Results](#results) |

239 tests, all on synthetic data, the database ones against a real Postgres 17 (no SQLite
stand-in), with 99% branch coverage ([Results](#results)).

## Results

All measured on one Windows 11 PC (Postgres 17.7 in Docker Desktop), on Oracle's Elixir's 2026
file (downloaded 11 December 2026) unless a row says otherwise.
[`docs/results/README.md`](docs/results/README.md) says which file holds which number.

| What | Number |
|---|---|
| Load: the 2026 file, 9,966 games, 119,592 CSV rows, 80 MB | loaded in **8.65 s** (one run, from the host); 0 games and 0 rows dropped, every game with 10 players; 167 games are "partial" (no timeline) and 13 more have empty 15-minute values |
| The win-probability model on the 2,312 games of the newest patches (16.16 to 16.23), never seen in training | logistic regression **log loss 0.503, Brier 0.168, ROC AUC 0.830**, against 0.690 / 0.249 / 0.5 for always predicting the base rate; LightGBM 0.508 / 0.170 / 0.826 ([`model-s18.json`](docs/results/model-s18.json)) |
| The same with each team's Elo rating before the game, on the 2,085 of those games where both teams had played 10+ games | **log loss 0.4964, Brier 0.1659, ROC AUC 0.8352**, against 0.5095 / 0.1711 / 0.8244 without Elo on the same games ([`model-s18.json`](docs/results/model-s18.json), `team_strength`) |
| The 2026 model on the season before its own (2025, 9,224 games), by a test written down before the data arrived | **Not shown to break**: no drift alarm on the season or on any of its 10 full months; log loss 0.516 / ROC AUC 0.820, within noise of 2026's held-out 0.503 / 0.830; a follow-up reads it as under-confident there, by a rule committed minutes before its result ([too close for timestamps to prove the order](docs/preregistrations.md#how-the-order-was-checked); [Watching for drift](#watching-for-drift)) |
| Do LEC games swing more? Noticed in 2026, then tested on 2025 (9,224 games) by a test written down first | **Replicates**, as registered: the team 2k down at 15 won **20.8%** of LEC games with a 2k+ lead (20 of 96) against 11.7% elsewhere (p = 0.0085); LEC's gold-lead slope 0.463 against 0.629 (p = 0.0073), but its team-pair cluster interval reaches 0 ([`lec-s18n/`](docs/results/lec-s18n/README.md)) |
| Load test, API in Docker (4 workers), 100 Locust users, 60 s, one run | **95.8 req/s, p50 33 ms, p95 140 ms**, 0 failures in 5,722 requests; each user waits 0.5 to 1.5 s between requests, so the rate is about what that think time allows ([the load test](docs/docker-stack.md)) |
| Tests | 239, against a real Postgres 17 (no SQLite stand-in), 99% branch coverage |

All 8 pre-registered tests on one page (the 2027 one not yet run), missed expectations included, with the commits that show which registrations provably came first: [`docs/preregistrations.md`](docs/preregistrations.md).

Every row, with the drift check's and the timings on a synthetic year-sized file: [every measurement](docs/measurements.md).

## What the 2026 season says

[`ANALYSIS.md`](ANALYSIS.md) is the write-up: six questions a caster gets asked, each
answered with intervals from the 2026 games with 15-minute data (the chart at the top is
its gold-lead curve).

- **A 15-minute gold lead:** every 1,000 gold multiplies the odds of winning by 1.75;
  +1,520 gold makes a 70% favourite and +3,940 a 90% one. Teams 2,000+ behind won 12.2% of the
  time, in games 6.5 minutes longer.
- **"A lead means less in this league":** not shown across leagues: no evidence it differs
  between the 18 big leagues (p = 0.27). The LEC looked loosest, so that was tested on 2025
  after the prediction was written down: LEC's comeback rate from 2k down was higher again
  (20.8% against 11.7%) and its curve flatter, "replicates" as registered, though the flatter
  curve isn't shown once repeat meetings of the same teams are allowed for
  ([`lec-s18n/`](docs/results/lec-s18n/README.md)).
- **Blue side** won 53.7%. Probably more of that edge is built before 15:00 than after, but
  about 30% of it (8% to 44%) is left once the state at 15 is accounted for.
- **First dragon** is worth about 1,170 gold at 15 (960 to 1,360).
- **Team strength** (Elo before the game, checked against a plan committed first): with it
  in the model, gold's coefficient moves by 5.8% (9.0% on the probability scale, post hoc;
  a rough rating likely understates it), and it adds to the prediction (held-out log loss
  0.5095 → 0.4964).

## Quickstart

Needs [uv](https://docs.astral.sh/uv/) and Docker.

```bash
git clone https://github.com/Julminus/rift-analytics
cd rift-analytics
uv sync
docker compose up -d --wait postgres     # Postgres 17 on 127.0.0.1:5433
uv run rift-analytics migrate            # create the star schema
uv run rift-analytics fetch 2026         # into data/raw/ (or a synthetic file: see below)
uv run rift-analytics load data/raw/2026_LoL_esports_match_data_from_OraclesElixir.csv
```

`load` prints one JSON line per file: games and rows written, every game or row it
dropped, by reason, and how many loaded games have fewer than 10 player rows. Run it
again on the same file and nothing changes.

If `fetch` reports Google Drive's download quota, download the year's CSV by hand from
<https://oracleselixir.com/tools/downloads> into `data/raw/`. `uv run rift-analytics fixture
--games 2000` writes a synthetic file in the same layout instead (fictional leagues, teams
and players) to `data/raw/fixture.csv`; load it with `uv run rift-analytics load
data/raw/fixture.csv`.

Other commands: `make test` (needs `make db`; without it the Postgres tests skip and the
run fails its 90% coverage floor, while `uv run pytest` runs the rest without the floor),
`make lint`, `make typecheck`, `make measure`. Without uv, the CLI also runs in Docker:
`docker compose run --rm cli migrate`, then `docker compose run --rm cli load
/data/raw/<file>.csv` (in Git Bash, prefix it with `MSYS_NO_PATHCONV=1`).

**The whole stack**, with only Docker and `make`: Postgres, the MLflow server (:5000), a
synthetic file loaded, the model trained and the API (:8000), then 60 s of Locust with 100 users.

```bash
mkdir -p data/raw loadtest/out   # on Linux, so these folders are yours, not root's
make stack
make loadtest
```

For real data, put the year's CSV in `data/raw/` and run `make stack FILE=<file>.csv` on a fresh
database: [the stack and the load test](docs/docker-stack.md).

## Architecture

```mermaid
flowchart LR
    OE["Oracle's Elixir<br/>yearly CSV"] --> R["read and validate<br/>pandas"]
    FX["synthetic fixture<br/>same layout"] --> R
    R -->|"one transaction, COPY"| PG[("Postgres 17<br/>2 fact tables, 5 dimensions")]
    PG --> SQL["5 SQL analyses<br/>and a notebook"]
    PG --> TR["train<br/>logistic regression, LightGBM,<br/>Elo variant"]
    TR --> ML["MLflow runs"]
    TR --> M["saved models<br/>models/, git-ignored"]
    PG --> DR["drift check"]
    M --> DR
    PG --> API["GraphQL API<br/>FastAPI, Ariadne"]
    M --> API
```

- **Star schema.** `fact_game` has one row per team per game and `fact_player_game` one per
  player per game, around team, player, patch, league and champion dimensions. An Alembic
  migration creates them. The diagram, the columns and each step of a load:
  [the schema and the loader](docs/schema-and-loader.md).
- **SQL.** Five plain `.sql` files (CTEs, `GROUPING SETS`, window functions, `LATERAL`,
  `FILTER`), each with a test that recounts its output from the raw CSV in pandas:
  [SQL analytics](docs/sql-analytics.md). [`notebooks/eda.ipynb`](notebooks/eda.ipynb) runs all five.
- **GraphQL API.** Per-request DataLoaders (a page of 2, 20 or 60 games with its teams, bans,
  players and champions costs at most 10 SELECTs), cursor pagination, and a row budget: the query
  that would take a request past 20,000 rows is refused. `predictWinProbability` uses the saved
  model, and with two team ids the Elo variant. The ratings are frozen when the model is trained:
  games loaded later count only after the next `train`. A screenshot, an example query and the
  details: [the GraphQL API](docs/graphql-api.md).

## The win-probability model

Given a team's side and its gold, XP, CS and kill differences at 15 minutes, how likely is it to
win? `rift-analytics train` fits a standardized logistic regression and LightGBM on the older
patches (16.01 to 16.15, 7,474 games), chooses between them on validation patches inside those, and
scores both on the newest (2,312 games). Logistic regression was chosen.

A second model adds blue's Elo rating minus red's before the game (start 1,500, K = 20, every game
with a result in date order), fitted where both teams had already played 10: 5,360 training and
2,085 test games. The main model stays team-blind on purpose. More: [the model](docs/model.md), and
its choices and limits in [`MODEL_CARD.md`](MODEL_CARD.md).

### Watching for drift

The model is trained once, so `rift-analytics drift` checks it on games it wasn't trained on:
feature drift (PSI), log loss beyond what the model expects of itself, and calibration, under an
alert rule committed before it ran on anything real.

- **The first rule (v1, the default) missed two of its own targets.** On 2026's held-out games it
  raised no alert on any of the 9 windows with 100+ games. On random 300-game batches of them it
  alerted 7.0% of the time (at most 5% expected), and caught gold differences inflated by 50% on
  purpose in 75.5% (at least 80% expected).
- **The second (`--rule v2`) judges only batches of 400+ games.** It was chosen on 2026 by a
  pre-registered 16-rule grid, before any 2025 game was on this machine. On 200 random 400-game
  batches of the search / held-out patches: false alarms 2.5% / 1.0%, gold ×1.5 caught
  85.5% / 97.0%, both targets met, the catch rate with no room to spare on the search patches. The
  held-out patches weren't fresh: v1's check had judged most of them.
- **On 2025: not shown to break.** That run's log loss hinted at under-confidence, so a follow-up
  measured it: calibration slope 1.18 (1.12 to 1.23), under-confident by the rule committed before
  it. That order rests on the session's word: the two commits are under 3 minutes apart
  ([how the order was checked](docs/preregistrations.md#how-the-order-was-checked)). Post hoc, the
  slope is consistent with 2025's smaller 15-minute leads; why they were smaller, this can't identify.
- **2027 is the forward test**, registered before any 2027 game exists
  ([`prereg-s18k-2027.md`](docs/prereg-s18k-2027.md)) and not yet run. Until it is, the drift
  command isn't run on 2027 games.

The rule's thresholds, every table and the 2025 and 2027 details:
[watching for drift](docs/watching-for-drift.md).

## The data

Oracle's Elixir publishes one CSV per year of professional games, 12 rows per game
([the input files](docs/schema-and-loader.md#the-input-files)).

The data belongs to Oracle's Elixir. Its downloads page says: "All data has been aggregated
and released by Tim Sevenhuysen of OraclesElixir.com. It is provided free of charge, and is
intended for use by analysts, commentators, and fans", and "Game statistics are the property
of Riot Games, and any usage of such data must follow Riot Games' terms and policies"
(read 11 December 2026). This repository publishes aggregates, charts and the few single
games named below. It does not redistribute the files or a model trained on them (`data/`
and `models/` are git-ignored; `rift-analytics train` makes your own). rift-analytics isn't
endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone
officially involved in producing or managing League of Legends. League of Legends and Riot
Games are trademarks or registered trademarks of Riot Games, Inc. Single games appear in two
places: the notebook's saved comebacks output (each league's three largest comebacks, 125
games: teams, date and gold difference at 15) and the [GraphQL screenshot](docs/graphql-api.md) (one Worlds game),
which are public results. The test fixture, `tests/fixtures/oe_sample.csv`, is synthetic: 24
made-up games generated by `rift-analytics fixture --games 24`.

## Design decisions and trade-offs

The reasons and costs of each are in [the full page](docs/design-decisions.md).

- **Delete and reinsert per game, not an upsert.** Re-running a file gives the same rows, and rows
  the source dropped go. The cost is rewriting a file's games on every run (8.80 s for
  10,000 synthetic games).
- **Names come from the latest game,** so loading 2025 after 2026 doesn't rename a team back. The old
  name isn't kept.
- **A row without a source id is keyed by its name,** which keeps partial games. A player who later
  gets an id becomes two rows.
- **Bans are five foreign-key columns on `fact_game`,** not a bridge table.
- **`COPY`, through the same connection as the transaction,** instead of one `INSERT` per row: the
  write step went from 17.37 s to 8.59 s on the synthetic year.
- **The tests use real Postgres,** because the loader relies on `ON CONFLICT`, `COPY`, `CASCADE` and
  CHECK constraints. In CI a broken database fails the build instead of skipping the tests.
- **The migrations ship inside the package,** so `rift-analytics migrate` works from a wheel or the
  Docker image.

## Limits

- **Associations, not effects.** What a gold lead is worth here is not the effect of a play.
- **One real year loaded so far** (2026; the 2025 file was only read from its CSV, for the model and
  LEC tests). Its load dropped nothing, so the drop rules are tested only on synthetic and hand-made
  edge cases.
- **A `gameid` is trusted to name one game.** Two different games with the same id overwrite each
  other without a warning.
- **The timings are from one PC,** and the real-data ones are single runs.
- **Nobody who watched these games has checked the commentary** in [`ANALYSIS.md`](ANALYSIS.md).

Patch names, the "unknown team" row and repeated rows: [all the data limits](docs/design-decisions.md#limits).

## Detail pages

| Page | What is in it |
|---|---|
| [`ANALYSIS.md`](ANALYSIS.md) | The 2026 season: six questions a caster gets asked |
| [`MODEL_CARD.md`](MODEL_CARD.md) | The model's data, choices, scores and limits |
| [Pre-registered tests](docs/preregistrations.md) | All 8, with verdicts and how their order was checked |
| [The model on 2025](docs/results/drift-2025/README.md), [its calibration](docs/results/calibration-s18i.md) | The registered 2025 run and its follow-up |
| [LEC on 2025](docs/results/lec-s18n/README.md) | The registered test of a pattern noticed in 2026 |
| [Watching for drift](docs/watching-for-drift.md) | Both alert rules, their measured power, 2025 and the 2027 plan |
| [The model](docs/model.md) | Training, the Elo variant, scores on real and synthetic data |
| [Schema and loader](docs/schema-and-loader.md) | The ER diagram, the input files, how a load works |
| [SQL analytics](docs/sql-analytics.md) | The five queries |
| [GraphQL API](docs/graphql-api.md) | An example query, batching, the row budget, errors |
| [Stack and load test](docs/docker-stack.md) | `make stack` step by step, what Locust sends |
| [Every measurement](docs/measurements.md), [raw results](docs/results/README.md) | Real and synthetic, and how to re-run each |
| [Design decisions and limits](docs/design-decisions.md) | Every decision, with its reasons |
| [What checked it](docs/how-this-was-built.md) | The sessions and the review rounds |
| [What's next, in full](docs/whats-next.md) | The three open tests |

## How this was built

[Claude Code](https://claude.com/claude-code), Anthropic's coding agent running Claude Opus,
wrote this repository from a written plan (not in the repository), at the repository owner's
request, from 2026-12-09. All 150 commits up to `v0.1.0` (2026-12-21) carry a
`Co-Authored-By: Claude Opus 5.5` trailer and were made under the owner's git identity.

**What Claude wrote:** the code, the tests, the SQL, the notebook, [`ANALYSIS.md`](ANALYSIS.md), the
model and its card, the synthetic fixture and its generator, the migration, the CI workflow,
`compose.yaml`, the Dockerfile, this README and `docs/`.

**What checked it:** the linters and tests, CI on Python 3.11 to 3.13, and fresh Claude reviewers
that read the finished code and then the fixes. The sessions and what the reviewers
found: [what checked it](docs/how-this-was-built.md).

**What still needs a person:** [`ANALYSIS.md`](ANALYSIS.md) is Claude's reading of the
numbers; nobody who watched these games has checked its commentary. Every number in it is
checked against the results files, not against the games.

## What's next

1. **The LEC hypothesis on 2027, and why.** 2026 hinted that LEC games swing more; on 2025 that
   replicated as registered, though the slope half's cluster interval reaches 0. Left: the same test
   on 2027 (no 2027 game seen yet, so a prediction can still be made blind), with an interval that
   allows for teams rather than team pairs; and the "why", which nothing here tests.
2. **Watch drift across seasons.** The 2027 forward test, and the re-training if it alerts, are
   registered and scripted; what is left is to run it once 2027 is over (from 2028-01-08).
3. **Test the lead-compression reading on 2027.** Post hoc, the slope above 1 on 2025 matches 2025's
   smaller leads. On 2027 it is registered first, and runs with item 2.

In full: [what's next](docs/whats-next.md).

## License

MIT for the code ([LICENSE](LICENSE)). The match data is Oracle's Elixir's and isn't
included.
