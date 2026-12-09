# Model card: win probability at 15 minutes

> **Status:** trained and measured on **synthetic data only**. The real Oracle's Elixir
> files could not be downloaded when this was built (see the README's status note). Every
> number below describes the code on a generated dataset whose winner is drawn from the
> 15-minute gold lead. None of it says how well the model predicts real games. Re-run
> `make train` after loading a real year, and replace this section.

## What it predicts

The probability that a team wins a professional League of Legends game, given the state of
the game at 15 minutes.

- **Input:** the team's side and its differences against the opponent at 15 minutes: gold,
  experience, creep score and kills (its value minus the opponent's).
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

## Results (synthetic data)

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

- **Synthetic until re-trained.** See the status note.
- **Only four features.** Oracle's Elixir files since 2024 stop at 15 minutes and carry gold,
  XP, CS, kills, assists and deaths at 10 and 15, but not towers, dragons, heralds or void
  grubs *at* 15; their columns are end-of-game totals, and using them would leak the result.
  The model therefore knows nothing about objectives taken before 15 minutes.
- **No draft, no teams.** The champions picked, team strength and league are left out on
  purpose: the question is "what is a 15-minute state worth", not "who wins". A model that
  knew the teams would be better at predicting and worse at answering that.
- **Leagues mixed.** One model across all leagues; a lead may be worth more in some leagues
  than others.
- **Patches overlap in time.** Leagues don't all move to a new patch on the same day, so
  an older patch can still be played after a newer one has started, and a few training
  games can be later than the first test game. The split keeps whole patches apart, not
  whole dates.
- **Patch drift.** A model trained on older patches is scored on newer ones on purpose, but
  it is not re-trained as the game changes.
- **Not for betting.** It is a description of past games, with no claim about future ones.

## How to reproduce

```bash
make db && uv run rift-analytics migrate
uv run rift-analytics load data/raw/<year>.csv     # the synthetic numbers above: load the file
                                                   # `rift-analytics fixture --games 2000 --seed 14` writes
make train                                         # writes models/, mlruns.db and docs/results/model-s15.json
uv run --with mlflow mlflow ui --backend-store-uri sqlite:///mlruns.db   # optional: browse the runs
```
