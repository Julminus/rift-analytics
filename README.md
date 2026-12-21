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

All measured on one Windows 11 PC (Postgres 17.7 in Docker Desktop). The real-data rows
come from Oracle's Elixir's 2026 file (downloaded 11 December 2026); the synthetic rows from
[`docs/results/load-s13.json`](docs/results/load-s13.json) and the `locust-s17` CSVs
([`docs/results/README.md`](docs/results/README.md) says which file holds which number).

| What | Number |
|---|---|
| **Real:** the 2026 file, 9,966 games, 119,592 CSV rows, 80 MB | loaded in **8.65 s** (one run, from the host); 0 games and 0 rows dropped, every game with 10 players; 167 games are "partial" (no timeline) and 13 more have empty 15-minute values |
| **Real:** the win-probability model on the 2,312 games of the newest patches (16.16 to 16.23), never seen in training | logistic regression **log loss 0.503, Brier 0.168, ROC AUC 0.830**, against 0.690 / 0.249 / 0.5 for always predicting the base rate; LightGBM 0.508 / 0.170 / 0.826 ([`model-s18.json`](docs/results/model-s18.json)); retrained inside the stack's container, the same four decimals |
| **Real:** the team-strength model (the same logistic regression plus each team's Elo rating before the game), on the 2,085 of those games where both teams had played 10+ games | **log loss 0.4964, Brier 0.1659, ROC AUC 0.8352**, against 0.5095 / 0.1711 / 0.8244 without Elo on the same games ([`model-s18.json`](docs/results/model-s18.json), `team_strength`); the API uses it when a prediction names both teams |
| **Real:** the drift check (`rift-analytics drift`), the shipped model against its held-out patches and months | **no alert** on any of the 9 windows with 100+ games (4 patches, 4 months, all 2,312 games); alerts on random 300-game batches of those games: as drawn **7.0%** (14 of 200; pre-registered "at most 5%", missed); gold differences ×1.5 **75.5%** ("at least 80%", missed), ×2 100%; 10% of results flipped 92.5% ([`drift-s18f.json`](docs/results/drift-s18f.json)) |
| **Real:** the drift check's v2 rule (v1's thresholds, judged on 400+ games), chosen on 2026 by a pre-registered 16-rule grid before any 2025 game was on this machine | random 400-game batches, search patches 16.16–16.17 / held-out 16.18–16.23: false alarms **2.5% / 1.0%** (target at most 5%), gold ×1.5 caught **85.5% / 97.0%** (target at least 80%) ([`drift-s18h.json`](docs/results/drift-s18h.json)) |
| **Real:** the 2026 model on the season before its own (2025, 9,224 games), by a test written down before the data arrived | **Not shown to break**: no drift alarm on the season or on any of its 10 full months; log loss 0.516 / ROC AUC 0.820, within noise of 2026's held-out 0.503 / 0.830; post hoc, its probabilities look slightly too cautious ([`drift-2025/`](docs/results/drift-2025/README.md)) |
| **Real:** load test, API in Docker (4 workers), 100 Locust users, 60 s | **95.8 req/s, p50 33 ms, p95 140 ms**, 0 failures in 5,722 requests ([`locust-s18-real-100users-4workers_stats.csv`](docs/results/locust-s18-real-100users-4workers_stats.csv)); the slowest query is a patch's champion meta, p50 98 ms |
| **Real:** do LEC games swing more? Noticed in 2026, then tested on 2025 (9,224 games) by a test written down first | **Replicates**, as registered: the team 2k down at 15 won **20.8%** of LEC games with a 2k+ lead (20 of 96) against 11.7% elsewhere (p = 0.0085); LEC's gold-lead slope 0.463 against 0.629 (p = 0.0073), but its team-pair cluster interval reaches 0 ([`lec-s18n/`](docs/results/lec-s18n/README.md)) |
| Tests | 239, against a real Postgres 17 (no SQLite stand-in), 99% branch coverage |

All 8 pre-registered tests on one page (the 2027 one not yet run), missed expectations included, with the commits that show which registrations provably came first: [`docs/preregistrations.md`](docs/preregistrations.md).

All six sessions are done. Sessions 1 to 5 were built on a synthetic file in the same layout
(Google Drive refused every download then, "Quota exceeded"); the real 2026 file arrived
later and session 6 ran everything on it: 9,966 games, 1 January to 6 December 2026. The
model's scores, the notebook, the query example and [`ANALYSIS.md`](ANALYSIS.md) are real
data. The rows below are from the synthetic file, except the 36-game extract of the real
2024 file:

| What | Number |
|---|---|
| A year-sized synthetic file: 10,000 games, 120,000 CSV rows, 45 MB | loaded in **9.5 s** end to end (median of 3): 0.3 s to read, 0.9 s to validate and split, 8.3 s to write |
| Synthetic: rows written | 20,000 `fact_game` + 100,000 `fact_player_game`, 73.8 MB of database |
| Synthetic: loading the same file again | **8.80 s**, and every table's row count is unchanged (the script asserts it) |
| `COPY` instead of one `INSERT` per row | write step 17.37 s → 8.59 s on the same file, measured at `c24cddb` and `37a5794` (the "before" run is [`load-s13.json` at `c24cddb`](https://github.com/Julminus/rift-analytics/blob/c24cddb/docs/results/load-s13.json)) |
| Synthetic: the same write from a container on the compose network | 4.3 s, one run (about half the host time is Docker Desktop's port forwarding; see [`docs/results/README.md`](docs/results/README.md)) |
| A 36-game extract of the real 2024 file (432 rows; not in this repo) | all 36 games and 360 player rows loaded, none dropped; 4 player rows named "unknown player" load without a player key |
| Synthetic (2,000 games): load test, API in Docker (4 workers), 100 Locust users, 60 s | 96.6 req/s, p50 24 ms, p95 120 ms, 0 failures in 5,778 requests ([`locust-s17-100users-4workers_stats.csv`](docs/results/locust-s17-100users-4workers_stats.csv)) |
| Synthetic: the same with 1 worker | 50.7 req/s (saturated), p50 890 ms, p95 2.3 s, 0 failures in 3,030 |
| Synthetic: 20 users, 1 worker | 19.8 req/s, p50 22 ms, p95 95 ms, 0 failures in 1,186 |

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
$ uv run rift-analytics query side_win_rates     # on the 2026 file (44 leagues; 4 shown)
     league  games  blue_wins  blue_win_rate  ci95_low  ci95_high
        LPL    674        350         0.5193    0.4816     0.5568
        LCK    502        283         0.5637    0.5200     0.6065
        LEC    383        218         0.5692    0.5192     0.6179
        ...
All leagues   9966       5337         0.5355    0.5257     0.5453
```

[`notebooks/eda.ipynb`](notebooks/eda.ipynb) runs all five and charts four of them (side
intervals, win rate by gold lead, champion presence, team lead against win rate). Its saved
outputs come from the 2026 file, and its first cell checks what is loaded (it says so when
the data is synthetic); `make notebook` re-runs it on whatever the database holds.

## The win-probability model

Given a team's side and its gold, XP, CS and kill differences at 15 minutes, how likely is
it to win? `rift-analytics train` (or `make train`) fits a standardized logistic regression
and LightGBM on the older patches, chooses between them on validation patches inside the
training patches, scores both on the newest patches (at least 20% of the games, never
splitting a patch), logs each run to MLflow (a local SQLite store) with its calibration
plot and model file, and saves the chosen one to `models/win15.joblib`. The details, the choices and the limits are in
[`MODEL_CARD.md`](MODEL_CARD.md).

On the 2026 file (trained on patches 16.01 to 16.15, 7,474 games; tested on 16.16 to 16.23,
2,312 games) logistic regression scores log loss 0.5031, Brier 0.1682 and ROC AUC 0.8295,
against 0.6901 for always predicting the base rate; LightGBM scores 0.5079, 0.1695 and
0.8263 ([`docs/results/model-s18.json`](docs/results/model-s18.json)). Nine of its ten
calibration bins hold their prediction within the 95% interval
([`ANALYSIS.md`](ANALYSIS.md#5-can-a-model-call-the-game-at-15)).

`train` also fits a **team-strength model**: the same logistic regression with a fifth
feature, blue's Elo rating minus red's before the game (start 1,500, K = 20, every game
with a result in date order: the method of
[`ANALYSIS.md`](ANALYSIS.md#6-is-a-lead-really-just-the-better-team) section 6, which now
imports it from [`elo.py`](src/rift_analytics/elo.py)). It is fitted and scored on the games
where both teams had already played 10, on the same patch split: 5,360 training and 2,085
test games. With Elo its test log loss is 0.4964 (Brier 0.1659, ROC AUC 0.8352); without
it, on the same games, 0.5095 (0.1711, 0.8244). It is saved beside the main model
(`models/win15_elo.joblib`) with every team's rating after the last game loaded, and
logged to MLflow as a run of its own (`logistic_regression_elo`, tagged `team_strength`). The main
model stays team-blind ([`MODEL_CARD.md`](MODEL_CARD.md) says why).

On the synthetic file (`fixture --games 2000 --seed 14`; 534 test games), logistic regression scores log loss 0.4745, Brier
0.1554 and ROC AUC 0.8562, against 0.6946 for always predicting the base rate; LightGBM
scores 0.4961, 0.1616 and 0.8453 ([`docs/results/model-s15.json`](docs/results/model-s15.json)).
That logistic regression wins says only that the generator is logistic in the gold lead.
The model needs the [model] extra (`uv sync` installs it with the dev tools); the loader's
Docker image doesn't carry it.

### Watching for drift

The model is trained once. A new season (a new map, new objectives, a different gold
economy) is where it could break, so `rift-analytics drift` (or `make drift`) checks it on
games it wasn't trained on:

```bash
uv run rift-analytics drift --model models/win15.joblib --patch 14.10   # exit 0 ok, 3 alert, 4 too few games
uv run rift-analytics drift --rule v2 --since 2026-08-01 --csv data/raw/2026_LoL_esports_match_data_from_OraclesElixir.csv
```

On the quickstart's synthetic file (`fixture`, default seed 13), `make drift` raises an alert (exit 3)
although the generator is the same for every patch: a false alarm, of the kind whose rate is
measured below; with `--seed 14` it reports ok. Read an alert on synthetic data as a demo of the
output, not as drift.

The batch is every game outside the model's training patches (named in the `win15.json`
beside it), narrowed by `--patch`, `--since` and `--until`; `--csv` reads files instead of the
database, and the training season must be among them. It prints a JSON report:

- **feature drift:** each feature's population stability index (PSI) against the training
  patches, in 10 bins cut at their deciles;
- **performance:** log loss, Brier score, ROC AUC, calibration-in-the-large (observed blue
  win rate minus mean prediction) and excess log loss (the log loss minus the log loss the
  model expects from its own predictions, so a batch of closer games isn't mistaken for a
  worse model), each with a 95% bootstrap interval over games.

The alert rule was committed before the check ran on anything real
([`docs/prereg-s18f-drift.md`](docs/prereg-s18f-drift.md)). On a batch of 100 or more games it
alerts when any feature's PSI is 0.25 or more, when excess log loss is 0.02 or more with its
interval above 0, or when calibration-in-the-large is 0.05 or more from 0 with its interval
excluding 0. A smaller batch gets "too few games" (exit 4). Games without a patch are left
out, as in training.

Measured on 2026 ([`docs/results/drift-s18f.json`](docs/results/drift-s18f.json), from the
raw CSV): the shipped model, trained on 16.01–16.15, raised **no alert** on any held-out
patch with 100+ games (16.16, 16.17, 16.18, 16.20: 320 to 782 games), any month (August to
November: 109 to 1,128) or all 2,312 games together, as expected, since re-training gained
nothing there. 16.22 (32 games), 16.23 (19) and December (9) were too few to judge; three or
all four of their features had a PSI over 0.25, which is what a handful of games does to a
10-bin PSI. To test the rule's
power, 200 random 300-game batches of the held-out games were checked as drawn and broken
on purpose:

| The same 200 batches | Alerted | Expected (pre-registered) |
|---|---|---|
| Unchanged (false alarms) | 7.0% | at most 5%: **missed** |
| Gold difference ×1.25 / ×1.5 / ×2 | 28.5% / 75.5% / 100% | ×1.5 and ×2 at least 80%: **×1.5 missed** |
| Results flipped in 5% / 10% / 20% of games | 50% / 92.5% / 100% | 10% and 20% at least 80%: held |
| Blue's wins turned to losses, 10% / 20% of them | 93% / 100% | 20% at least 80%: held |

Two expectations failed: the false-alarm rate is above 5%, and a 50% gold inflation is caught
three times in four, not four in five. Neither miss is far outside chance (14 of 200 would
happen about one time in eight if the true rate were 5%), and "nothing wrong" is relative:
the batches come from patches where re-training gained nothing, but the pool they are drawn
from has an excess log loss of 0.010 itself (−0.009 to 0.030, so not distinguishable from 0),
half the alert line, so some of those 7% may be real, small drift. After the run (post hoc, not registered), unchanged batches drawn the
same way (seed 18) at other sizes alerted 13.5% of the time at 100 games, 10% at 200, 7% at
300 and 2.5% at 600 or 1,000 (two batches share games, about 13% of them at 300 and 43% at
1,000, so these are not 200 independent tries). Read an alert on a few hundred games as "look closer" and judge a season on 600 or
more. Also post hoc: two overlapping pairs of windows had a calibration-in-the-large
interval just excluding 0 (16.16 and August, which share most of their games, +3.3 and +3.4
points; 16.17 and September −3.5 and −3.6); the 0.05 floor is what kept them from alerting. The breaks are synthetic, and the check needs results, so it
can only run after a batch of games has been played.

**A v2 rule, fixed before 2025 exists here.** Because v1 missed two of its own targets, a v2
was chosen on 2026 alone while the 2025 file still could not be downloaded
([`docs/prereg-s18h-drift-2025.md`](docs/prereg-s18h-drift-2025.md): the targets, a 16-rule
grid and the selection rule were committed before the search; the chosen rule and its 2025
plan before any 2025 game). The grid searched batches of patches 16.16–16.17 only; 16.18–16.23
(910 games) were kept for one check of the chosen rule, though S18f had already judged most
of them and its post-hoc sweep, which pointed to bigger batches, had used them
([`docs/results/drift-s18h.json`](docs/results/drift-s18h.json),
`scripts/drift_s18h.py`). The grid's pick, **v2, keeps v1's thresholds and judges only
batches of 400 or more games** (`rift-analytics drift --rule v2`; v1 stays the default and
reproduces S18f's file byte for byte):

| 200 batches of 400 games | Search (16.16–16.17) | Held out (16.18–16.23) | Target |
|---|---|---|---|
| Unchanged (false alarms) | 2.5% | 1.0% | at most 5%: met |
| Gold difference ×1.5 | 85.5% | 97.0% | at least 80%: met |
| Gold ×1.25 / results flipped 5% | 40.5% / 61.5% | 23.5% / 61.5% | reported |

Neither a 97.5% (Bonferroni) interval nor a 0.03 excess threshold helped: the first pushed power
below 80% at 300 and 400 games, and the second changed no batch at all: in these batches, an
excess whose interval cleared 0 on 300+ games was already above 0.03. The power target is met
with no room to spare on the search games (171 of 200; Wilson interval 80.0% to 89.7% if the
batches were independent, which they aren't: a batch is 29% of the search games and 44% of
the held-out ones). The held-out 97% owes its gain to PSI: excess log loss caught 80.5% there
(with or without PSI) and PSI 76.5%, against 85.5% and 1% on the search batches. v2 also gives up something: a batch
of 100 to 399 games, which v1 judged, can no longer alert. On 2025 the registered reading, in this order: the whole season alerting
through excess log loss or calibration means the model broke; otherwise 2 or 3 months
alerting that way (by how many are judged) mean part of 2025 broke; otherwise the season
alerting through PSI alone means the game moved but the model held; otherwise, not shown to
break. `scripts/drift_2025.sh` runs all of it (part 3 of the registration, added after two
reviews and still before any 2025 game).

**On 2025: not shown to break.** The script ran once, as committed, on the 2025 file
([`docs/results/drift-2025/`](docs/results/drift-2025/README.md), raw output unedited). The
season's 9,224 games raised no alert: excess log loss −0.0295 (−0.0372 to −0.0220),
calibration-in-the-large −0.0002 (−0.0084 to 0.0083), largest PSI 0.10 (`xp_diff_15`).
January to October, the 10 months with 400+ games, were all "ok" (3 were needed for "part of
2025 broke"); November and December were too few. Of the 11 patches with 400+ games, 15.17
alerted through PSI alone (0.263); patches are reported, not counted. Post hoc: excess log
loss is negative on the season and in every judged month, six of them with the whole
interval below 0. Negative excess is a calibration error, not "better than expected": it is
consistent with under-confidence (probabilities too close to 50%), and B, which is
one-sided, doesn't watch for it. A shift in the base rate is ruled out (calibration-in-the-large
about 0). A follow-up registered before it ran (S18i,
[`docs/results/calibration-s18i.md`](docs/results/calibration-s18i.md)) measured the
calibration slope: 1.18 (1.12 to 1.23) on 2025 against 0.96 (0.88 to 1.05) on 2026's held-out
games. By its registered rule the model is under-confident on 2025, and on rated games the
gap between seasons (0.18) persists after a pre-game Elo term (0.16, interval above 0), so the
mix of teams, as Elo measures it, doesn't explain it. Post hoc, not registered: 2025's
15-minute leads were about 20% smaller (gold difference SD 2,560 against 3,130 on the training
games) and meant about as much, slightly less: with each feature rescaled to the training
spread the slope is 0.94 (0.90 to 0.98). That is consistent with 2025's leads being narrower
for reasons this can't identify (pace, economy, meta, or a different mix of games in the
file), not with a model that is timid in general; "under-confident" describes the result, it
doesn't explain it. Log loss 0.516 and ROC AUC 0.820 are 0.013 higher and
0.010 lower than on 2026's held-out games (0.503, 0.830), inside those games' 95% intervals:
not distinguishable. The comparison with the training games (0.496, 0.835) is in-sample, and
the two seasons' games differ (the log loss the model expects from its own probabilities is
0.546 on 2025, 0.493 on 2026's held-out games). 2025 is the season before the model's, so
2027 is still the forward test.

**2027, registered before it exists.** The forward test is written down while Oracle's
Elixir has no 2027 file ([`docs/prereg-s18k-2027.md`](docs/prereg-s18k-2027.md), S18k, git
tag `prereg-s18k-final`): the model and the 2026 file by sha256, and one run on the first download
made on or after 2028-01-08. It repeats S18h's v2 drift run on the 2027 season, each month
and each patch, read by the same decision rule, and measures the calibration slope two ways:
with the features as they come, and with each feature rescaled from 2027's spread to the
training games' (S18i's post hoc rescale, now registered, with team-pair cluster intervals).
The lead-spread reading "replicates" only if the spread of the model's predictions moved by
5% or more, the slope moved with it (its interval wholly on the side the spread predicts),
and the rescaled slope's interval sits inside 0.85 to 1.15; a spread that moves while the
slope stays near 1 reads "does not replicate", and so does a slope that departs while the
spread stays put. If the drift verdict is "broke" or "part of
2027 broke", the model is re-trained on 2027 by a procedure fixed in the same file, and the
README says so. `scripts/forward_2027.py` runs it in two steps: `--record` hashes the 2027
file into `input.json`, which is committed and pushed, and then the analysis, which refuses
to run before that date, before `input.json` is committed, on any other file, or while
anything in its output folder isn't committed, ignored files included, or on a 2027 patch name that isn't a plain file name (amendments 1 to 3, appended to the registration after the tag). Its tests
run it on a synthetic stand-in. Until then, the drift command above is not run on 2027 games. What GitHub shows: the first version (`6e1bbc9`) was on GitHub by
2026-12-14T19:51:26Z (CI run 49377633655), the revision after two independent reviews
(`b128e4c`, tag `prereg-s18k`) by 20:02:58Z (49379966904), the registered version after a
third (`42bd219`, tag `prereg-s18k-final`) by 20:09:50Z (49381375458), and one bug fix found
by a fourth (`d6c1b93`, named in the registration) by 20:16:30Z (49382753853); every run
green, two weeks before any 2027 game could be played.

## The GraphQL API

`rift-analytics serve` (or `make serve`) starts it at `http://127.0.0.1:8000/graphql`; a
browser there gets Ariadne's GraphQL explorer, and `GET /health` reports the database and
the model. The schema is [`src/rift_analytics/schema.graphql`](src/rift_analytics/schema.graphql),
written first and served as is (Ariadne binds resolvers to it).

![The GraphQL explorer: the newest Worlds game in the 2026 file and a prediction](docs/img/s18-graphql.png)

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
  withTeams: predictWinProbability(input: {side: BLUE, goldDiff15: 0, xpDiff15: 0,
      csDiff15: 0, killDiff15: 0, blueTeam: "oe:team:ce499dea30cfce118f4fe85da0227e8",
      redTeam: "oe:team:50f58982d91a36557ec8aec52ab014f"}) { probability model eloDiff }
  t1: team(id: "oe:team:ce499dea30cfce118f4fe85da0227e8") {
    name elo { rating games rated asOf } }
}
```

The league and team ids above are from the 2026 file, and patch 14.10 from the synthetic one
(2026's are 16.01 to 16.23). On the synthetic file the whole query fails (`data` is null:
"unknown team ..."); there, use `league: "FXL North"` and team ids such as `fx:team:002` and
`fx:team:006`.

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
  Given `blueTeam` and `redTeam` (team ids, as `team(id:)` takes them), it uses the
  team-strength model and the two teams' ratings, and returns their difference as `eloDiff`;
  without them it answers as before. On the 2026 model, T1 on blue against Gen.G (the
  `withTeams` query above) with every 15-minute difference even gets 41.0% (Elo gap −103),
  where the team-blind model says 51.9%
  ([`predict-s18-teams.json`](docs/results/predict-s18-teams.json)). An unknown team, a team with fewer than 10 games,
  one id without the other or the same team twice is an error. The ratings are frozen when
  the model is trained: games loaded later count only after the next `train`.
- **`Team.elo`** shows a team's frozen rating: `rating`, `games` (with a result),
  `rated` (at least the 10 games a prediction needs) and `asOf` (the last game the ratings
  include); null without a team-strength model or for a team with no game in it (one first
  loaded after training, say). It is read
  from the loaded model, not the database, so it costs nothing from the row budget. On the
  2026 model T1 is 1,637.28 after 178 games and Gen.G 1,740.29 after 148, as of
  6 December ([`predict-s18-teams.json`](docs/results/predict-s18-teams.json)). The saved
  `win15_elo.json` also holds each team's name (the one on its latest game), so it reads
  on its own.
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
think-time limit with a p95 of 120 ms. All of it ran on one Windows 11 PC. On the 2026 file
(9,966 games) the same test gave 95.8 req/s, p50 33 ms and p95 140 ms against the synthetic
load's 24 and 120 ms: more teams, players and champions cost the nested queries about 10 to
20 ms.

## Quickstart

Needs [uv](https://docs.astral.sh/uv/) and Docker.

```bash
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

## The data

Oracle's Elixir publishes one CSV per year of professional games from many leagues, 12 rows
per game: one per player (`participantid` 1-10) and one per team (100 for blue, 200 for
red). Since 2024 the files stop at 15 minutes; earlier years also have 20- and 25-minute
columns, which this schema doesn't load. About one game in ten is `partial`: it lacks the
timeline columns and sometimes player ids.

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
games: teams, date and gold difference at 15) and the GraphQL screenshot (one Worlds game),
which are public results. The test fixture, `tests/fixtures/oe_sample.csv`, is synthetic: 24
made-up games generated by `rift-analytics fixture --games 24`.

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
- One real year loaded so far (2026; the 2025 file was only read from its CSV, for the model
  and LEC tests). Its load dropped nothing, so the drop rules above are tested only on
  synthetic and hand-made edge cases.

## How this was built

[Claude Code](https://claude.com/claude-code), Anthropic's coding agent running Claude Opus,
wrote this repository from a written plan (not in the repository). Sessions S13 (the data
layer), S14 (SQL analytics), S15 (the model), S16 (the API) and S17 (the stack and the
load test) ran on 2026-12-09 and 10 in one Claude Code session started by hand in the evening, at the repository owner's request; S18 (the real 2026 data, the model re-trained on it and [`ANALYSIS.md`](ANALYSIS.md)) ran on 2026-12-11 the same way. The team-strength model in the API ran on 2026-12-12, unattended overnight, from a one-paragraph brief, the drift check on 2026-12-13 the same way, and its v2 rule on 2026-12-14. Every commit carries a `Co-Authored-By: Claude Opus 5.5` trailer
and was made under the owner's git identity.

**What Claude wrote:** the code, the tests, the SQL, the notebook, [`ANALYSIS.md`](ANALYSIS.md), the model and its card, the synthetic fixture
and its generator, the migration, the CI workflow, `compose.yaml`, the Dockerfile and this README.

**What checked it:** a fresh Opus reviewer read the finished code and found 14 issues
(1 high: one team row without a `gameid` made the whole file fail). A second fresh
reviewer read only the fixes and found 2 medium regressions in them (rows without a
participant id counted as duplicates of each other, and "unknown team" games dropped) and
4 low issues; 3 of the 4 low ones were fixed too, and the fourth is the last item under
[Limits](#limits). Each fix has a test that fails on the code before it. S18 and its two
follow-ups (team strength and staleness in [`ANALYSIS.md`](ANALYSIS.md), each with its
method committed in `docs/prereg-*.md` before it ran) each had a fresh Opus review and then
a second one of the fixes; they caught a blue-side claim the first draft overstated, a sign
written backwards and a scale mixed up, all corrected in the commits that follow them.
Those last fixes had no reviewer of their own, so on 2026-12-15 three more fresh Opus
reviewers read them (the second round's fixes for S13 to S18, and the last fixes of S18b to
S18l), each given the findings the fix was meant to address. Every fix held, and every number
they recomputed matched its results file. One test could not fail: the 100 x 100 teams page
under the 20,000-row budget costs 1,919 rows on the fixture's 18 teams, so it would have
passed at the old 10,000. It now charges the full page (`7251a76`), and a fresh review of
that commit found nothing of medium severity or higher. A later pass added the missing test
of S18k's season-batch floor and, as amendment 2 appended to the prereg, made the re-run
guard apply before every run, not only once a `forward-2027.json` exists (`c1bc940`). An
audit of those commits on 2026-12-19 tried the guards on purpose: a file git ignores in the
output folder didn't count, and a 2027 patch name like `x/../../y` made the run write outside
it on Windows. Amendment 3 closes both (`bdd08b2`), with a test for each and for four more
hand-made breaks of the guards that no test caught.
Before each commit, the staged files were exported to an empty folder,
installed from the lockfile and run through ruff, mypy (strict) and pytest against
Postgres (`scripts/verify_staged.sh`); CI runs the same on Python 3.11 to 3.13 and loads the
fixture twice through `docker compose`.

**What still needs a person:** [`ANALYSIS.md`](ANALYSIS.md) is Claude's reading of the
numbers; nobody who watched these games has checked its commentary. Every number in it is
checked against the results files, not against the games.

## What's next

1. **The LEC hypothesis on 2027, and why.** 2026 hinted that LEC games swing more (the
   flattest gold-lead curve, and the most comebacks from 2k down among the 32 leagues with 60+
   such games), noticed in the same data. On 2025 it was registered first and then run
   ([`docs/prereg-s18n-lec-2025.md`](docs/prereg-s18n-lec-2025.md)): **replicates**, the
   comeback half's team-pair cluster interval (narrowly) above 0, the slope half's reaching 0
   ([`docs/results/lec-s18n/`](docs/results/lec-s18n/README.md)). Left: the same test on
   2027 (no 2027 game seen yet, so a prediction can still be made blind), with an interval
   that allows for teams rather than team pairs; and the "why", which nothing here tests
   (how evenly matched LEC teams are, draft or format).
2. **Watch drift across seasons.** Within 2026, re-training before each patch gained nothing
   (gain in log loss −0.0001; [`ANALYSIS.md`](ANALYSIS.md#5-can-a-model-call-the-game-at-15)); a
   new season, with a new map or objectives, is where it could break. The check is built and
   measured ([Watching for drift](#watching-for-drift)), and a v2 rule and the exact 2025
   run were registered ([`docs/prereg-s18h-drift-2025.md`](docs/prereg-s18h-drift-2025.md))
   and run: on 2025 the model is not shown to break
   ([`docs/results/drift-2025/`](docs/results/drift-2025/README.md)). The 2027 forward test,
   and the re-training if it alerts, are registered
   ([`docs/prereg-s18k-2027.md`](docs/prereg-s18k-2027.md)) and scripted
   (`scripts/forward_2027.py`); what is left is to run it once 2027 is over (from 2028-01-08).
3. **Test the lead-compression reading on 2027.** Post hoc, the 2026 model's slope above 1
   on 2025 matches 2025's smaller 15-minute leads
   ([`docs/results/calibration-s18i.md`](docs/results/calibration-s18i.md)). It can't be
   registered on 2025 now that the answer is seen. On 2027 it is registered first: the
   calibration slope with the features as they come and standardised within the season, and
   what counts as "replicates" ([`docs/prereg-s18k-2027.md`](docs/prereg-s18k-2027.md)). It
   runs with item 2.

## License

MIT for the code ([LICENSE](LICENSE)). The match data is Oracle's Elixir's and isn't
included.
