# Model card: win probability at 15 minutes

> **Status:** trained and measured on Oracle's Elixir's 2026 file (9,966 games, 1 January
> to 6 December 2026, downloaded 11 December 2026). The first version was built on a
> synthetic file, when the real one couldn't be downloaded; its numbers are kept below,
> labelled, for comparison.

## What it predicts

The probability that a team wins a professional League of Legends game, given the state of
the game at 15 minutes.

- **Input:** the team's side and its differences against the opponent at 15 minutes: gold,
  experience, creep score and kills (its value minus the opponent's). The team-strength
  variant also takes both teams, for their Elo ratings before the game (below).
- **Output:** a probability between 0 and 1.
- **Point of view:** the model is trained on one row per game from blue's side; a red-side
  question is asked as blue with the differences flipped, and the answer is 1 − p
  (`model.win_probability`). Blue's average advantage lives in the intercept, not in a
  feature.

## Training data

- One row per game with timeline data (`data_completeness = 'complete'` and every feature
  present), from `fact_game` (`model.GAMES_SQL`).
- **Split by time, never at random:** patches are ordered by the median date of their
  games, and the latest patches that hold at least 20% of the games are the test set. A
  patch is never split between train and test. Ordering by date places a patch whatever
  its name looks like (`14.10`, `25.S1.1`), and the median keeps one mis-dated game from
  moving a whole patch. Training needs games from at least 3 patches (test, validation and
  training). Because whole patches are held out, the test share
  can be well over 20% (on the synthetic file: 534 of 1,803 games, 29.6%, the three newest
  of ten patches). Games without a patch can't be placed in time and are left out (counted
  in the output as `games_without_patch`).
- **Chosen without the test set:** the training patches are split the same way again; both
  models are fitted on the older part and the one with the lower log loss on the newer part
  (the validation patches) is chosen. Then both are refitted on all training patches and
  scored on the test set, so the test scores below played no part in the choice.

## Models

| | Logistic regression | LightGBM |
|---|---|---|
| Role | baseline | challenger |
| Settings | standardized features, C = 1 | 300 trees, learning rate 0.03, 7 leaves, at least 50 games per leaf, 80% row subsampling |
| Why | four features with a roughly monotonic effect; easy to read and to calibrate | to see whether interactions (gold lead × kill lead) add anything |

The one chosen on the validation patches is saved (`models/win15.joblib`) and used by the API.

**The team-strength variant.** `train` also fits the logistic regression (same settings,
not chosen between models) with a fifth feature, `elo_diff`: blue's Elo rating minus red's
before the game ([`src/rift_analytics/elo.py`](src/rift_analytics/elo.py): start 1,500,
K = 20, no side advantage, one pool for every league, replayed over every game with a
result, partial ones included, in date order; the method pre-registered for
[`ANALYSIS.md`](ANALYSIS.md#6-is-a-lead-really-just-the-better-team) section 6). It is
trained and tested on the games where both teams had already played at least 10, on the
main model's patch split, and the same model without `elo_diff` is scored on the same games
for comparison. It is saved as `models/win15_elo.joblib`, with every team's rating, game
count and name after the last game loaded in `win15_elo.json`; the API uses it only when a
question names both teams, each with at least 10 games, and shows a team's rating as
`Team.elo`.

## Results (Oracle's Elixir 2026)

From [`docs/results/model-s18.json`](docs/results/model-s18.json): 9,786 games with
15-minute data; 7,474 training games (patches 16.01 to 16.15) and 2,312 test games (16.16,
16.17, 16.18, 16.20, 16.22 and 16.23; 23.6%). On the validation patches (16.13 to 16.15,
fitted on the older ones), logistic regression scored a log loss of 0.4746 and LightGBM
0.4779, so logistic regression was chosen.

| | Log loss | Brier | ROC AUC | Accuracy |
|---|---|---|---|---|
| Base rate (always predict the training blue win rate) | 0.6901 | 0.2485 | 0.5 | 53.9% |
| Logistic regression (chosen) | **0.5031** | **0.1682** | **0.8295** | 74.9% |
| LightGBM | 0.5079 | 0.1695 | 0.8263 | 74.4% |

The team-strength variant, on the 2,085 test games (of the 2,312) where both teams had 10+
prior games, trained on the 5,360 such training games (`team_strength` in the same file):

| | Log loss | Brier | ROC AUC | Accuracy |
|---|---|---|---|---|
| Logistic regression, four features | 0.5095 | 0.1711 | 0.8244 | 73.9% |
| Logistic regression, four features + Elo difference | **0.4964** | **0.1659** | **0.8352** | 75.5% |

These log losses equal, to four decimals, those ANALYSIS.md section 6 reports from its own
unpenalized fit.
They are on a subset, so they don't compare with the 0.5031 above. The ratings in this test
keep updating through the test patches (each game uses every earlier result), while the API
uses ratings frozen when the model was trained; for games played long after training, the
saved ratings are staler than the ones scored here, so expect less than this gain.

![Calibration on the 2026 test patches, with 95% intervals](docs/img/s18-calibration.png)

In 9 of the 10 probability bins the observed blue win rate is within the 95% interval of
the prediction; the 30-40% bin over-predicts (35.1% against 28.4% observed, 211 games). With
ten bins, about one miss in two runs is expected by chance
([`docs/results/analysis-s18.json`](docs/results/analysis-s18.json), `calibration`).
The same training run inside the stack's container (`make stack FILE=...`) gives the same
four decimals.

## Results (synthetic data, the first version)

From [`docs/results/model-s15.json`](docs/results/model-s15.json), on the file
`rift-analytics fixture --games 2000 --seed 14` writes: 1,269 training games (patches 14.01
to 14.07) and 534 test games (14.08 to 14.10). On the validation patches (14.06 and 14.07,
fitted on 14.01 to 14.05), logistic regression scored a log loss of 0.4616 and LightGBM
0.4880, so logistic regression was chosen.

| | Log loss | Brier | ROC AUC | Accuracy |
|---|---|---|---|---|
| Base rate (always predict the training blue win rate) | 0.6946 | 0.2507 | 0.5 | 50.6% |
| Logistic regression (chosen) | **0.4745** | **0.1554** | **0.8562** | 77.5% |
| LightGBM | 0.4961 | 0.1616 | 0.8453 | 77.7% |

![Calibration on the synthetic test set](docs/img/calibration-s15-synthetic.png)

Logistic regression winning here is expected, not a finding: the generator draws the winner
from a logistic function of the gold lead, so the baseline is the true model's shape.

## Limitations

- **One year.** Trained and tested within 2026. It was also checked on 2025, the season before
  ("Patch drift" below); how it holds on a later year is untested.
- **Only four features.** Oracle's Elixir files since 2024 stop at 15 minutes and carry gold,
  XP, CS, kills, assists and deaths at 10 and 15, but not towers, dragons, heralds or void
  grubs *at* 15; their columns are end-of-game totals, and using them would leak the result.
  The model therefore knows nothing about objectives taken before 15 minutes.
- **No draft, no teams in the main model.** The champions picked, team strength and league
  are left out on purpose: the question is "what is a 15-minute state worth", not "who
  wins". A model that knew the teams would be better at predicting and worse at answering
  that. Measured on 2026: adding the Elo difference before the game lowers held-out log loss
  from 0.5095 to 0.4964 on the games where both teams had 10+ prior games, and moves gold's
  coefficient by 5.8% (9.0% on the probability scale, post hoc;
  [`ANALYSIS.md`](ANALYSIS.md#6-is-a-lead-really-just-the-better-team)). So the Elo model
  is a separate variant, for "who wins from here", used only when the teams are named.
- **Team strength is one rough rating.** No margin of victory, no side advantage, leagues
  linked only through a few international events, and a team under a new id restarts at
  1,500. The ratings are frozen when the model is trained: a team's later games count only
  after the next `train`, and a team new since then is unknown to the API.
- **Leagues mixed.** One model across all leagues. On 2026, a test of one gold-lead slope
  for all 18 leagues with 250+ games against one slope per league doesn't reject the single
  slope (p = 0.27; [`ANALYSIS.md`](ANALYSIS.md#2-that-lead-means-less-in-this-league-does-it)),
  so pooling is defensible, not proven.
- **Patches overlap in time.** Leagues don't all move to a new patch on the same day, so
  an older patch can still be played after a newer one has started, and a few training
  games can be later than the first test game. The split keeps whole patches apart, not
  whole dates.
- **Patch drift.** A model trained on older patches is scored on newer ones on purpose, and
  it is not re-trained as the game changes. On 2026 that cost nothing measurable: re-fitting
  before each test patch made the pooled log loss 0.0001 worse (gain −0.0001, −0.0004 to
  0.0001; a weak test, since the re-fit is mostly the same data;
  [`ANALYSIS.md`](ANALYSIS.md#5-can-a-model-call-the-game-at-15)). A new season may differ:
  `rift-analytics drift` is the check to run on it (["Watching for drift"](docs/watching-for-drift.md)). On 2026 it
  raised no alert on any held-out patch or month of 100+ games, and on random 300-game
  batches of those games, from patches where re-training gained nothing, it alerted 7% of
  the time (pre-registered at most 5%: missed), and it caught a 1.5× gold inflation in 75.5%
  of batches (80% expected: missed)
  ([`docs/results/drift-s18f.json`](docs/results/drift-s18f.json)). A v2 rule (v1's
  thresholds on 400+ games; `--rule v2`) met both targets on 2026 (false alarms 2.5% and
  1.0%, gold ×1.5 caught 85.5% and 97.0%, on search and held-out patches; the held-out gain
  came from PSI, and S18f had already seen those patches) and was registered for 2025 ([`docs/prereg-s18h-drift-2025.md`](docs/prereg-s18h-drift-2025.md)).
  Run on the 2025 season (9,224 games), it found the model **not shown to break**: no alert
  on the season or on any of the 10 judged months
  ([`docs/results/drift-2025/`](docs/results/drift-2025/README.md)). Post hoc: excess log loss
  is negative there (−0.0295, −0.0372 to −0.0220), consistent with under-confidence
  (probabilities too close to 50%; measured since, registered first: calibration slope 1.18,
  1.12 to 1.23, against 0.96 on 2026's held-out games, and on rated games the gap between
  seasons, 0.18, persists after a pre-game Elo term, 0.16. Post hoc, not registered: 2025's
  15-minute leads were about 20% smaller and meant about as much, slightly less: rescaled to
  the training spread the slope is 0.94 (0.90 to 0.98), which is consistent with 2025's leads
  being narrower for reasons this can't identify (pace, economy, meta, or a different mix of
  games in the file), not with a model that is timid in general;
  [`docs/results/calibration-s18i.md`](docs/results/calibration-s18i.md)), which the one-sided rule
  doesn't watch for. Log loss 0.516 and ROC AUC 0.820 are 0.013 higher and 0.010 lower than
  on 2026's held-out games (0.503, 0.830), inside those games' 95% intervals: not
  distinguishable. The training-games comparison is in-sample, and the populations differ
  (the model's expected log loss is 0.546 on 2025, 0.493 on 2026's held-out games). 2025 is
  the season before the model's, not after it.
- **Not for betting.** It is a description of past games, with no claim about future ones.

## How to reproduce

```bash
make db && uv run rift-analytics migrate
uv run rift-analytics load data/raw/<year>.csv     # the synthetic numbers above: load the file
                                                   # `rift-analytics fixture --games 2000 --seed 14` writes
make train                                         # writes models/, mlruns.db and docs/results/model-s15.json
uv run --with mlflow mlflow ui --backend-store-uri sqlite:///mlruns.db   # optional: browse the runs
```

The 2026 numbers need the real file in a database of its own (the loader never deletes
other games, so loading it next to the synthetic file would mix them):

```bash
docker compose exec -T postgres psql -U rift -d rift -c "create database rift_2026"
export RIFT_DATABASE_URL=postgresql+psycopg://rift:rift@127.0.0.1:5433/rift_2026
uv run rift-analytics migrate
uv run rift-analytics load data/raw/2026_LoL_esports_match_data_from_OraclesElixir.csv
uv run rift-analytics train --out models --json docs/results/model-s18.json
```
