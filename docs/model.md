# The win-probability model

Moved from the [README](../README.md#the-win-probability-model), which has the short version.

Given a team's side and its gold, XP, CS and kill differences at 15 minutes, how likely is
it to win? `rift-analytics train` (or `make train`) fits a standardized logistic regression
and LightGBM on the older patches, chooses between them on validation patches inside the
training patches, scores both on the newest patches (at least 20% of the games, never
splitting a patch), logs each run to MLflow (a local SQLite store) with its calibration
plot and model file, and saves the chosen one to `models/win15.joblib`. The details, the choices and the limits are in
[`MODEL_CARD.md`](../MODEL_CARD.md).

On the 2026 file (trained on patches 16.01 to 16.15, 7,474 games; tested on 16.16 to 16.23,
2,312 games) logistic regression scores log loss 0.5031, Brier 0.1682 and ROC AUC 0.8295,
against 0.6901 for always predicting the base rate; LightGBM scores 0.5079, 0.1695 and
0.8263 ([`docs/results/model-s18.json`](results/model-s18.json)). Nine of its ten
calibration bins hold their prediction within the 95% interval
([`ANALYSIS.md`](../ANALYSIS.md#5-can-a-model-call-the-game-at-15)).

`train` also fits a **team-strength model**: the same logistic regression with a fifth
feature, blue's Elo rating minus red's before the game (start 1,500, K = 20, every game
with a result in date order: the method of
[`ANALYSIS.md`](../ANALYSIS.md#6-is-a-lead-really-just-the-better-team) section 6, which now
imports it from [`elo.py`](../src/rift_analytics/elo.py)). It is fitted and scored on the games
where both teams had already played 10, on the same patch split: 5,360 training and 2,085
test games. With Elo its test log loss is 0.4964 (Brier 0.1659, ROC AUC 0.8352); without
it, on the same games, 0.5095 (0.1711, 0.8244). It is saved beside the main model
(`models/win15_elo.joblib`) with every team's rating after the last game loaded, and
logged to MLflow as a run of its own (`logistic_regression_elo`, tagged `team_strength`). The main
model stays team-blind ([`MODEL_CARD.md`](../MODEL_CARD.md) says why).

On the synthetic file (`fixture --games 2000 --seed 14`; 534 test games), logistic regression scores log loss 0.4745, Brier
0.1554 and ROC AUC 0.8562, against 0.6946 for always predicting the base rate; LightGBM
scores 0.4961, 0.1616 and 0.8453 ([`docs/results/model-s15.json`](results/model-s15.json)).
That logistic regression wins says only that the generator is logistic in the gold lead.
The model needs the [model] extra (`uv sync` installs it with the dev tools); the Docker image,
one for the CLI and the API, carries it.

How the trained model is checked on later games: [watching for drift](watching-for-drift.md).
