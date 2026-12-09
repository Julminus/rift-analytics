"""Win probability from the state of a game at 15 minutes.

One row per game, from blue's side: blue's gold, XP, CS and kill difference against red at
15 minutes, and whether blue won. Side is not a feature, it is the point of view: the
intercept carries blue's advantage, and a red-side question is answered by flipping the
differences and taking 1 - p (`win_probability`).

The split is by time, never at random: games are ordered by patch (then date), and the
latest patches holding at least `test_share` of the games are the test set. A model
trained on later patches than it is tested on would see the meta it is asked about.

Two models: a standardized logistic regression (the baseline) and LightGBM. Both report
log loss, Brier score and ROC AUC on the test set, and a calibration table (predicted vs
observed win rate in 10 bins of predicted probability).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sqlalchemy import Engine, text

FEATURES = ("gold_diff_15", "xp_diff_15", "cs_diff_15", "kill_diff_15")

GAMES_SQL = """
select
    b.gameid,
    b.game_date,
    p.patch,
    p.major,
    p.minor,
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


@dataclass
class Split:
    train: pd.DataFrame
    test: pd.DataFrame
    train_patches: list[str]
    test_patches: list[str]


def time_split(games: pd.DataFrame, test_share: float = 0.2) -> Split:
    """The latest patches that hold at least `test_share` of the games are the test set.

    Patches are ordered by (major, minor), and by their first game when the patch isn't
    N.N; a game without a patch is ordered by its date among them. A patch is never split
    between train and test.
    """
    if not 0 < test_share < 1:
        raise ValueError(f"test_share must be between 0 and 1, not {test_share}")
    g = games.assign(patch=games["patch"].fillna("unknown"))
    first = g.groupby("patch")["game_date"].min()
    order = (
        g.groupby("patch")[["major", "minor"]]
        .first()
        .assign(first_game=first)
        .sort_values(["major", "minor", "first_game"], na_position="last")
        .index.tolist()
    )
    counts = g["patch"].value_counts()
    test_patches: list[str] = []
    held_out = 0
    for patch in reversed(order):  # newest first, until the share is reached
        if held_out >= test_share * len(g):
            break
        test_patches.append(patch)
        held_out += int(counts[patch])
    if len(test_patches) == len(order):
        raise ValueError(
            f"can't hold out {test_share:.0%} of the games without using every patch "
            f"({len(order)} patch(es)); load more patches or lower test_share"
        )
    is_test = g["patch"].isin(test_patches)
    return Split(
        train=g[~is_test].reset_index(drop=True),
        test=g[is_test].reset_index(drop=True),
        train_patches=[p for p in order if p not in test_patches],
        test_patches=list(reversed(test_patches)),
    )


def make_models(seed: int = 15) -> dict[str, Any]:
    from lightgbm import LGBMClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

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
    from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score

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
    models: dict[str, dict[str, Any]] = field(default_factory=dict)
    chosen: str = ""
    mlflow_run_ids: dict[str, str] = field(default_factory=dict)


def train(
    engine: Engine,
    out_dir: Path,
    test_share: float = 0.2,
    tracking_uri: str | None = None,
    seed: int = 15,
) -> TrainResult:
    """Fit both models on the older patches, score them on the newest, log each to MLflow,
    and save the one with the lower test log loss to out_dir/win15.joblib (with its
    metadata in win15.json)."""
    games = load_games(engine)
    if len(games) < 50:
        raise ValueError(f"only {len(games)} complete games loaded; training needs at least 50")
    split = time_split(games, test_share)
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
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    fitted = {}
    for name, model in make_models(seed).items():
        model.fit(X_train, y_train)
        p = model.predict_proba(X_test)[:, 1]
        result.models[name] = evaluate(y_test, p)
        fitted[name] = model
    result.chosen = min(result.models, key=lambda n: result.models[n]["log_loss"])
    meta = {
        "model": result.chosen,
        "features": list(FEATURES),
        "point_of_view": "blue",
        "trained_on_patches": split.train_patches,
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
    return result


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
    mlflow.set_experiment("win-probability-15")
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
            mlflow.log_dict({"calibration": m["calibration"]}, "calibration.json")
            mlflow.log_artifact(str(out_dir / "calibration.png"))
            path = out_dir / f"{name}.joblib"
            joblib.dump(model, path)
            mlflow.log_artifact(str(path), artifact_path="model")
            mlflow.set_tag("chosen", str(name == result.chosen).lower())
            ids[name] = run.info.run_id
    return ids


def _hyperparameters(model: Any) -> dict[str, Any]:
    """The estimator's own settings (the last pipeline step), as MLflow params."""
    est = model.steps[-1][1] if hasattr(model, "steps") else model
    keep = {"C", "n_estimators", "learning_rate", "num_leaves", "min_child_samples", "subsample"}
    keep |= {"reg_lambda"}
    return {k: v for k, v in est.get_params().items() if k in keep}


def win_probability(model: Any, side: str, diffs: dict[str, float]) -> float:
    """P(this side wins) from its own differences at 15 minutes (its gold minus the
    opponent's, and so on). The model is trained from blue's side, so a red-side question
    is asked as blue with the differences flipped, and the answer is 1 - p."""
    if side not in ("Blue", "Red"):
        raise ValueError(f"side must be 'Blue' or 'Red', not {side!r}")
    missing = [f for f in FEATURES if f not in diffs]
    if missing:
        raise ValueError(f"missing feature(s): {', '.join(missing)}")
    sign = 1.0 if side == "Blue" else -1.0
    row = pd.DataFrame([{f: sign * float(diffs[f]) for f in FEATURES}])
    p_blue = float(model.predict_proba(row)[0, 1])
    return p_blue if side == "Blue" else 1.0 - p_blue


def result_json(result: TrainResult) -> dict[str, Any]:
    return asdict(result)
