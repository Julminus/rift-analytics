"""Win probability from the state of a game at 15 minutes.

One row per game, from blue's side: blue's gold, XP, CS and kill difference against red at
15 minutes, and whether blue won. Side is not a feature, it is the point of view: the
intercept carries blue's advantage, and a red-side question is answered by flipping the
differences and taking 1 - p (`win_probability`).

The split is by time, never at random: patches are ordered by their first game, and the
latest patches holding at least `test_share` of the games are the test set. A model
trained on later patches than it is tested on would see the meta it is asked about. The
model is chosen on a validation split of the training patches, never on the test set.

Two models: a standardized logistic regression (the baseline) and LightGBM. Both report
log loss, Brier score and ROC AUC on the test set, and a calibration table (predicted vs
observed win rate in 10 bins of predicted probability).

A third model adds team strength: the same logistic regression plus `elo_diff`, blue's Elo
rating minus red's before the game (`rift_analytics.elo`), fitted and scored on the games
where both teams had already played `elo.MIN_PRIOR_GAMES`. It is saved beside the main model
with every team's latest rating and name, for questions that name both teams. The main model
stays team-blind on purpose (MODEL_CARD.md says why).
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sqlalchemy import Engine, text

from rift_analytics import elo, etl
from rift_analytics.schema import FACT_GAME_METRICS

FEATURES = ("gold_diff_15", "xp_diff_15", "cs_diff_15", "kill_diff_15")
ELO_FEATURES = (*FEATURES, "elo_diff")
EXPERIMENT = "win-probability-15"
ELO_RUN = "logistic_regression_elo"  # the team-strength model's name in its metadata and MLflow

GAMES_SQL = """
select
    b.gameid,
    b.game_date,
    p.patch,
    b.golddiffat15 as gold_diff_15,
    b.xpdiffat15 as xp_diff_15,
    b.csdiffat15 as cs_diff_15,
    b.killsat15 - r.killsat15 as kill_diff_15,
    b.result::int as blue_win
from fact_game as b
join fact_game as r on r.gameid = b.gameid and r.side = 'Red'
left join dim_patch as p on p.patch_key = b.patch_key
where b.side = 'Blue'
  and b.data_completeness = 'complete'
  and b.golddiffat15 is not null and b.xpdiffat15 is not null and b.csdiffat15 is not null
  and b.killsat15 is not null and r.killsat15 is not null
  and b.result is not null
order by b.game_date, b.gameid
"""


def load_games(engine: Engine) -> pd.DataFrame:
    """One row per complete game, blue's point of view, oldest first."""
    with engine.connect() as conn:
        df = pd.read_sql_query(text(GAMES_SQL), conn)
    df[list(FEATURES)] = df[list(FEATURES)].astype(float)
    return df


def games_from_csv(paths: Sequence[Path]) -> pd.DataFrame:
    """The rows `load_games` returns once these files are loaded, read from the CSVs with no
    database: the loader's checks and integer conversion; a game in two files comes from the
    later one."""
    frames: list[pd.DataFrame] = []
    for path in paths:
        prepared = etl.prepare(etl.read_csv(path))
        # A game a later file drops is deleted by its load, so it goes from the earlier ones.
        gone = set(prepared.dropped_game_ids)
        frames = [f[~f["gameid"].isin(gone)] for f in frames] + [prepared.games]
    teams = pd.concat(frames).drop_duplicates(["gameid", "side"], keep="last")
    blue = teams[teams["side"].eq("Blue") & teams["datacompleteness"].eq("complete")]
    blue, red = blue.set_index("gameid"), teams[teams["side"].eq("Red")].set_index("gameid")
    b, r = etl._convert(blue, FACT_GAME_METRICS), etl._convert(red, FACT_GAME_METRICS)
    games = pd.DataFrame(
        {
            "game_date": blue["date"],
            "patch": blue["patch"],
            "gold_diff_15": b["golddiffat15"],
            "xp_diff_15": b["xpdiffat15"],
            "cs_diff_15": b["csdiffat15"],
            "kill_diff_15": b["killsat15"] - r["killsat15"].reindex(b.index),
            "blue_win": b["result"],
        }
    ).dropna(subset=[*FEATURES, "blue_win"])
    games[list(FEATURES)] = games[list(FEATURES)].astype(float)
    games["blue_win"] = games["blue_win"].astype(int)
    games = games.rename_axis("gameid").reset_index()
    return games.sort_values(["game_date", "gameid"], kind="stable").reset_index(drop=True)


@dataclass
class Split:
    train: pd.DataFrame
    test: pd.DataFrame
    train_patches: list[str]
    test_patches: list[str]


def time_split(games: pd.DataFrame, test_share: float = 0.2) -> Split:
    """The latest patches that hold at least `test_share` of the games are the test set; a
    patch is never split between train and test.

    Patches are ordered by the median date of their games, so a patch named in any style
    ("14.10", "25.S1.1") sits where it was played, 14.10 comes after 14.9 because it was
    played later, and one mis-dated game can't move a whole patch. Games without a patch
    can't be placed and must be left out by the caller.
    """
    if not 0 < test_share < 1:
        raise ValueError(f"test_share must be between 0 and 1, not {test_share}")
    if games["patch"].isna().any():
        raise ValueError("games without a patch can't be placed in time; drop them first")
    when = games.groupby("patch")["game_date"].median().sort_values(kind="stable")
    order = when.index.tolist()
    counts = games["patch"].value_counts()
    test_patches: list[str] = []
    held_out = 0
    for patch in reversed(order):  # newest first, until the share is reached
        if held_out >= test_share * len(games):
            break
        test_patches.append(patch)
        held_out += int(counts[patch])
    if len(test_patches) == len(order):
        raise ValueError(
            f"can't hold out {test_share:.0%} of the games without using every patch "
            f"({len(order)} patch(es)); load more patches or lower test_share"
        )
    is_test = games["patch"].isin(test_patches)
    return Split(
        train=games[~is_test].reset_index(drop=True),
        test=games[is_test].reset_index(drop=True),
        train_patches=[p for p in order if p not in test_patches],
        test_patches=list(reversed(test_patches)),
    )


def make_models(seed: int = 15) -> dict[str, Any]:
    return {
        "logistic_regression": make_pipeline(StandardScaler(), LogisticRegression(C=1.0)),
        # Shallow and heavily regularized: a few thousand games and four features.
        "lightgbm": LGBMClassifier(
            n_estimators=300,
            learning_rate=0.03,
            num_leaves=7,
            min_child_samples=50,
            subsample=0.8,
            subsample_freq=1,
            colsample_bytree=1.0,
            reg_lambda=1.0,
            random_state=seed,
            verbose=-1,
        ),
    }


def evaluate(y: np.ndarray, p: np.ndarray, bins: int = 10) -> dict[str, Any]:
    """Log loss, Brier score, ROC AUC and accuracy, and a calibration table: games in 10
    equal-width bins of predicted probability, with the mean prediction and the observed
    win rate in each (empty bins are left out)."""
    p = np.clip(p, 1e-6, 1 - 1e-6)
    which = np.minimum((p * bins).astype(int), bins - 1)
    table = [
        {
            "bin": f"{b / bins:.1f}-{(b + 1) / bins:.1f}",
            "games": int((which == b).sum()),
            "mean_predicted": round(float(p[which == b].mean()), 4),
            "observed": round(float(y[which == b].mean()), 4),
        }
        for b in range(bins)
        if (which == b).any()
    ]
    return {
        "log_loss": round(float(log_loss(y, p, labels=[0, 1])), 4),
        "brier": round(float(brier_score_loss(y, p)), 4),
        "roc_auc": round(float(roc_auc_score(y, p)), 4) if len(set(y)) == 2 else None,
        "accuracy": round(float(((p >= 0.5) == y).mean()), 4),
        "calibration": table,
    }


@dataclass
class TrainResult:
    games: int
    train_games: int
    test_games: int
    train_patches: list[str]
    test_patches: list[str]
    test_blue_win_rate: float
    baseline: dict[str, Any]  # always predict the training set's blue win rate
    games_without_patch: int = 0  # left out: they can't be placed in time
    validation_patches: list[str] = field(default_factory=list)
    validation_log_loss: dict[str, float] = field(default_factory=dict)  # what chose the model
    models: dict[str, dict[str, Any]] = field(default_factory=dict)  # test scores
    chosen: str = ""
    mlflow_run_ids: dict[str, str] = field(default_factory=dict)
    # Logistic regression with and without elo_diff on the same rated games; None if too few.
    team_strength: dict[str, Any] | None = None


def train(
    engine: Engine,
    out_dir: Path,
    test_share: float = 0.2,
    tracking_uri: str | None = None,
    seed: int = 15,
) -> TrainResult:
    """Choose a model, then score it, without the test set touching the choice:

    1. split off the newest patches as the test set (`time_split`);
    2. split the training patches the same way again; fit both models on the older part
       and choose the one with the lower log loss on the newer part (validation);
    3. refit both on all training patches, score both on the test set, log each to MLflow,
       and save the chosen one to out_dir/win15.joblib (its metadata in win15.json);
    4. on the same split, fit logistic regression with and without the Elo difference on
       the rated games and save the Elo one, with every team's rating and name, to
       out_dir/win15_elo.joblib and win15_elo.json (`_train_team_strength`).
    """
    loaded = load_games(engine)
    games = loaded.dropna(subset=["patch"]).reset_index(drop=True)
    if len(games) < 50:
        n = len(games)
        raise ValueError(f"only {n} complete games with a patch; training needs at least 50")
    if games["patch"].nunique() < 3:
        raise ValueError(
            f"training needs games from at least 3 patches (test, validation and training); "
            f"{games['patch'].nunique()} loaded"
        )
    # An older Elo model goes first, so a run that fails later can't leave it beside a new
    # main model for the API to pair with it.
    for old in ("win15_elo.joblib", "win15_elo.json"):
        (out_dir / old).unlink(missing_ok=True)
    split = time_split(games, test_share)
    inner = time_split(split.train, test_share)
    parts = {"training": split.train, "validation training": inner.train}
    parts |= {"validation": inner.test, "test": split.test}
    for part, rows in parts.items():
        if rows["blue_win"].nunique() < 2:
            raise ValueError(f"the {part} games have only one result; load more games")
    X_train, y_train = split.train[list(FEATURES)], split.train["blue_win"].to_numpy()
    X_test, y_test = split.test[list(FEATURES)], split.test["blue_win"].to_numpy()
    base_rate = float(y_train.mean())
    result = TrainResult(
        games=len(games),
        train_games=len(split.train),
        test_games=len(split.test),
        train_patches=split.train_patches,
        test_patches=split.test_patches,
        test_blue_win_rate=round(float(y_test.mean()), 4),
        baseline=evaluate(y_test, np.full(len(y_test), base_rate)),
        games_without_patch=len(loaded) - len(games),
        validation_patches=inner.test_patches,
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    X_inner, y_inner = inner.train[list(FEATURES)], inner.train["blue_win"].to_numpy()
    for name, model in make_models(seed).items():
        model.fit(X_inner, y_inner)
        p = model.predict_proba(inner.test[list(FEATURES)])[:, 1]
        scores = evaluate(inner.test["blue_win"].to_numpy(), p)
        result.validation_log_loss[name] = scores["log_loss"]
    result.chosen = min(result.validation_log_loss, key=lambda n: result.validation_log_loss[n])
    fitted = {}
    for name, model in make_models(seed).items():
        model.fit(X_train, y_train)
        result.models[name] = evaluate(y_test, model.predict_proba(X_test)[:, 1])
        fitted[name] = model
    meta = {
        "model": result.chosen,
        "features": list(FEATURES),
        "point_of_view": "blue",
        "trained_on_patches": split.train_patches,
        "chosen_on_validation_patches": inner.test_patches,
        "test_patches": split.test_patches,
        "test_metrics": {
            k: v for k, v in result.models[result.chosen].items() if k != "calibration"
        },
    }
    joblib.dump(fitted[result.chosen], out_dir / "win15.joblib")
    (out_dir / "win15.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    _plot_calibration(result, out_dir / "calibration.png")
    if tracking_uri is not None:
        result.mlflow_run_ids = _log_to_mlflow(result, fitted, out_dir, tracking_uri, seed)
    result.team_strength = _train_team_strength(engine, split, out_dir, seed)
    if tracking_uri is not None and result.team_strength is not None:
        result.mlflow_run_ids[ELO_RUN] = _log_elo_to_mlflow(result.team_strength, out_dir, seed)
    return result


def _train_team_strength(
    engine: Engine, split: Split, out_dir: Path, seed: int
) -> dict[str, Any] | None:
    """Logistic regression with and without elo_diff, both fitted on the rated training games
    and scored on the rated test games, so the two scores compare. Ratings replay every game
    with a result, partial ones too, as ANALYSIS.md section 6 does. Saves the Elo model and
    every team's rating after the last game (and name); returns None, with no Elo model saved (train
    removed any older one first), when the rated games are too few to fit and score."""
    model_path, meta_path = out_dir / "win15_elo.joblib", out_dir / "win15_elo.json"
    results = elo.load_results(engine)
    with engine.connect() as conn:
        names: dict[str, str] = dict(
            conn.execute(text("select team_id, team_name from dim_team")).all()
        )
    before = elo.elo_before(results)
    rated = before[before["min_prior_games"] >= elo.MIN_PRIOR_GAMES][["gameid", "elo_diff"]]
    train, test = (part.merge(rated, on="gameid") for part in (split.train, split.test))
    if min(train["blue_win"].nunique(), test["blue_win"].nunique()) < 2:
        return None
    report: dict[str, Any] = {
        "k": elo.K,
        "min_prior_games": elo.MIN_PRIOR_GAMES,
        "train_games": len(train),
        "test_games": len(test),
    }
    fitted = None
    for name, features in (("four_features", FEATURES), ("four_features_plus_elo", ELO_FEATURES)):
        fitted = make_models(seed)["logistic_regression"].fit(
            train[list(features)], train["blue_win"]
        )
        p = fitted.predict_proba(test[list(features)])[:, 1]
        report[name] = evaluate(test["blue_win"].to_numpy(), p)
    meta = {
        "model": ELO_RUN,
        "features": list(ELO_FEATURES),
        "point_of_view": "blue",
        "trained_on_patches": split.train_patches,
        "test_patches": split.test_patches,
        "test_metrics": {
            k: v for k, v in report["four_features_plus_elo"].items() if k != "calibration"
        },
        "k": elo.K,
        "min_prior_games": elo.MIN_PRIOR_GAMES,
        "ratings_after": str(results["game_date"].max()),
        # Each team's name too (dim_team's, from its latest game), so a reader needs no CSV.
        "teams": {t: r | {"name": names[t]} for t, r in elo.ratings_after(results).items()},
    }
    joblib.dump(fitted, model_path)
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return report


def _plot_calibration(result: TrainResult, path: Path) -> None:
    """Predicted against observed win rate per bin, one line per model; the diagonal is a
    perfectly calibrated model."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    colors = {"logistic_regression": "#2a78d6", "lightgbm": "#eb6834"}
    fig, ax = plt.subplots(figsize=(5.5, 5), facecolor="#fcfcfb")
    ax.set_facecolor("#fcfcfb")
    ax.plot([0, 1], [0, 1], color="#898781", lw=1, ls="--", label="perfect calibration")
    for name, metrics in result.models.items():
        t = metrics["calibration"]
        ax.plot(
            [r["mean_predicted"] for r in t],
            [r["observed"] for r in t],
            marker="o",
            ms=8,
            lw=2,
            color=colors.get(name, "#2a78d6"),
            label=f"{name} (log loss {metrics['log_loss']:.3f})",
        )
    ax.set(
        xlim=(0, 1),
        ylim=(0, 1),
        xlabel="predicted blue win probability",
        ylabel="observed blue win rate",
    )
    ax.grid(color="#e1e0d9", lw=0.6)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(frameon=False, loc="upper left")
    ax.set_title(
        f"Calibration on {result.test_games:,} test games ({', '.join(result.test_patches)})",
        fontsize=10,
    )
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def _log_to_mlflow(
    result: TrainResult, fitted: dict[str, Any], out_dir: Path, tracking_uri: str, seed: int
) -> dict[str, str]:
    import mlflow

    mlflow.set_tracking_uri(tracking_uri)
    if mlflow.get_experiment_by_name(EXPERIMENT) is None:
        # Artifacts next to a SQLite store, not in ./mlruns of whatever folder this runs in.
        where = None
        if tracking_uri.startswith("sqlite:///"):
            db_file = Path(tracking_uri.removeprefix("sqlite:///")).resolve()
            where = (db_file.parent / "mlruns").as_uri()
        mlflow.create_experiment(EXPERIMENT, artifact_location=where)
    mlflow.set_experiment(EXPERIMENT)
    ids = {}
    for name, model in fitted.items():
        with mlflow.start_run(run_name=name) as run:
            mlflow.log_params(
                {
                    "model": name,
                    "features": ",".join(FEATURES),
                    "train_games": result.train_games,
                    "test_games": result.test_games,
                    "test_patches": ",".join(result.test_patches),
                    "seed": seed,
                    **{f"hp_{k}": v for k, v in _hyperparameters(model).items()},
                }
            )
            m = result.models[name]
            scores = {k: m[k] for k in ("log_loss", "brier", "roc_auc", "accuracy")}
            mlflow.log_metrics({k: v for k, v in scores.items() if v is not None})
            mlflow.log_metric("baseline_log_loss", result.baseline["log_loss"])
            mlflow.log_metric("validation_log_loss", result.validation_log_loss[name])
            mlflow.log_dict({"calibration": m["calibration"]}, "calibration.json")
            mlflow.log_artifact(str(out_dir / "calibration.png"))
            path = out_dir / f"{name}.joblib"
            joblib.dump(model, path)
            mlflow.log_artifact(str(path), artifact_path="model")
            mlflow.set_tag("chosen", str(name == result.chosen).lower())
            ids[name] = run.info.run_id
    return ids


def _log_elo_to_mlflow(report: dict[str, Any], out_dir: Path, seed: int) -> str:
    """The team-strength model as one more run in the experiment `_log_to_mlflow` set; its
    scores are on the rated test games only, with the same games' score without Elo beside."""
    import mlflow

    with mlflow.start_run(run_name=ELO_RUN) as run:
        mlflow.log_params(
            {
                "model": ELO_RUN,
                "features": ",".join(ELO_FEATURES),
                "train_games": report["train_games"],
                "test_games": report["test_games"],
                "elo_k": report["k"],
                "elo_min_prior_games": report["min_prior_games"],
                "seed": seed,
            }
        )
        m, without = report["four_features_plus_elo"], report["four_features"]
        scores = {k: m[k] for k in ("log_loss", "brier", "roc_auc", "accuracy")}
        mlflow.log_metrics({k: v for k, v in scores.items() if v is not None})
        mlflow.log_metric("without_elo_log_loss", without["log_loss"])
        mlflow.log_artifact(str(out_dir / "win15_elo.joblib"), artifact_path="model")
        mlflow.log_artifact(str(out_dir / "win15_elo.json"))
        mlflow.set_tag("chosen", "false")  # served only when the request names both teams
        mlflow.set_tag("team_strength", "true")
        return str(run.info.run_id)


def _hyperparameters(model: Any) -> dict[str, Any]:
    """The estimator's own settings (the last pipeline step), as MLflow params."""
    est = model.steps[-1][1] if hasattr(model, "steps") else model
    keep = {"C", "n_estimators", "learning_rate", "num_leaves", "min_child_samples", "subsample"}
    keep |= {"reg_lambda"}
    return {k: v for k, v in est.get_params().items() if k in keep}


def win_probability(
    model: Any, side: str, diffs: dict[str, float], features: tuple[str, ...] = FEATURES
) -> float:
    """P(this side wins) from its own differences at 15 minutes (its gold minus the
    opponent's, and so on; for the Elo model also its rating minus the opponent's). The model
    is trained from blue's side, so a red-side question is asked as blue with the
    differences flipped, and the answer is 1 - p."""
    if side not in ("Blue", "Red"):
        raise ValueError(f"side must be 'Blue' or 'Red', not {side!r}")
    missing = [f for f in features if f not in diffs]
    if missing:
        raise ValueError(f"missing feature(s): {', '.join(missing)}")
    sign = 1.0 if side == "Blue" else -1.0
    row = pd.DataFrame([{f: sign * float(diffs[f]) for f in features}])
    p_blue = float(model.predict_proba(row)[0, 1])
    return p_blue if side == "Blue" else 1.0 - p_blue


def result_json(result: TrainResult) -> dict[str, Any]:
    return asdict(result)
