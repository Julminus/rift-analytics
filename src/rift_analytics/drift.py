"""Is the model still right on new games? Feature and performance drift against the window it
was trained on, with the alert rule pre-registered in docs/prereg-s18f-drift.md.

- Feature drift: the population stability index (PSI) of each model feature, the batch
  against the training window, in 10 bins cut at the training window's deciles.
- Performance: log loss, Brier score, ROC AUC, calibration-in-the-large (observed win rate
  minus mean prediction) and excess log loss (log loss minus the log loss the model expects
  from its own predictions, which is 0 for a calibrated model whatever the mix of games), each
  with a 95% bootstrap interval over games.
- Alert, on a batch of at least `min_games` games, when any of:
  A. a feature's PSI >= `psi`;
  B. excess log loss >= `excess_log_loss` and its interval is above 0;
  C. |calibration-in-the-large| >= `citl` and its interval excludes 0,
  with the intervals of B and C at level 1 - `alpha`. RULES["v1"] is S18f's rule; RULES["v2"]
  was chosen on 2026 alone (docs/prereg-s18h-drift-2025.md) before any 2025 game was read.
"""

from __future__ import annotations

from typing import Any, NamedTuple

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from rift_analytics.model import FEATURES


class Rule(NamedTuple):
    psi: float
    excess_log_loss: float
    citl: float
    min_games: int
    alpha: float  # B's and C's intervals are at level 1 - alpha


RULES = {
    "v1": Rule(psi=0.25, excess_log_loss=0.02, citl=0.05, min_games=100, alpha=0.05),
    # S18h's grid pick: v1's thresholds, but judged only on 400+ games
    "v2": Rule(psi=0.25, excess_log_loss=0.02, citl=0.05, min_games=400, alpha=0.05),
}
BOOTSTRAP = 1_000
SEED = 18
CHUNK = 100  # resamples at a time, so memory grows with the batch, not batch x BOOTSTRAP


def split(
    games: pd.DataFrame,
    trained_on: list[str],
    patches: list[str] | None = None,
    since: str | None = None,
    until: str | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(reference, batch): the games of the model's training patches, and the games asked for
    (patches, and dates from `since` up to but not including `until`; all by default),
    never a game of a training patch. Games without a patch are left out, as `train` does:
    they can't be told apart from training games."""
    games = games.dropna(subset=["patch"])
    in_training = games["patch"].isin(trained_on).to_numpy(bool)
    keep = ~in_training
    if patches:
        keep &= games["patch"].isin(patches).to_numpy(bool)
    if since:
        keep &= (games["game_date"] >= pd.Timestamp(since)).to_numpy(bool)
    if until:
        keep &= (games["game_date"] < pd.Timestamp(until)).to_numpy(bool)
    reference, batch = games[in_training], games[keep]
    if reference.empty:
        raise ValueError("none of the model's training patches is loaded; load its season too")
    if batch.empty:
        raise ValueError("no game outside the model's training patches matches the batch")
    return reference.reset_index(drop=True), batch.reset_index(drop=True)


def psi(reference: np.ndarray, batch: np.ndarray, bins: int = 10) -> float:
    """Population stability index, in bins cut at the reference's quantiles (repeated cut
    points merged, so a discrete feature gets fewer bins); shares floored at 0.0001."""
    edges = np.unique(np.quantile(reference, np.linspace(0, 1, bins + 1)[1:-1]))

    def shares(x: np.ndarray) -> np.ndarray:
        counts = np.bincount(np.searchsorted(edges, x, side="right"), minlength=len(edges) + 1)
        return np.maximum(counts / len(x), 1e-4)

    ref, new = shares(reference), shares(batch)
    return float(np.sum((new - ref) * np.log(new / ref)))


def _per_game(y: np.ndarray, p: np.ndarray) -> dict[str, np.ndarray]:
    p = np.clip(p, 1e-6, 1 - 1e-6)  # as model.evaluate, so 0 or 1 can't give inf
    loss = -(y * np.log(p) + (1 - y) * np.log(1 - p))
    expected = -(p * np.log(p) + (1 - p) * np.log(1 - p))
    return {
        "log_loss": loss,
        "brier": (p - y) ** 2,
        "calibration_in_the_large": y - p,
        "excess_log_loss": loss - expected,
    }


def _auc(weights: np.ndarray, y: np.ndarray, p: np.ndarray) -> np.ndarray:
    """ROC AUC of each bootstrap resample (a row of `weights`: how often each game was drawn),
    ties counted half, without materializing the resamples."""
    order = np.argsort(p, kind="stable")
    w, ys, ps = weights[:, order], y[order], p[order]
    starts = np.flatnonzero(np.r_[True, np.diff(ps) > 0])  # one group per distinct prediction
    pos = np.add.reduceat(w * ys, starts, axis=1)
    neg = np.add.reduceat(w * (1 - ys), starts, axis=1)
    below = np.cumsum(neg, axis=1) - neg  # losses predicted lower than this group
    with np.errstate(invalid="ignore", divide="ignore"):  # a resample with one result: nan
        return np.asarray((pos * (below + neg / 2)).sum(1) / (pos.sum(1) * neg.sum(1)))


def performance(
    y: np.ndarray, p: np.ndarray, bootstrap: int = BOOTSTRAP, seed: int = SEED, alpha: float = 0.05
) -> dict[str, tuple[float, float, float]]:
    """Each metric as (value, and the 100 alpha/2 and 100 (1 - alpha/2) percentiles of
    `bootstrap` resamples of games); the same seed draws the same resamples at any alpha."""
    q = [50 * alpha, 100 - 50 * alpha]
    n, rng = len(y), np.random.default_rng(seed)
    per_game = _per_game(y, p)
    boots: dict[str, list[np.ndarray]] = {k: [] for k in [*per_game, "roc_auc"]}
    for start in range(0, bootstrap, CHUNK):
        rows = min(CHUNK, bootstrap - start)
        idx = rng.integers(0, n, (rows, n))
        flat = (idx + n * np.arange(rows)[:, None]).ravel()  # resample i's draws, offset i * n
        weights = np.bincount(flat, minlength=rows * n).reshape(rows, n)  # draws per game
        for name, v in per_game.items():
            boots[name].append(weights @ v / n)
        boots["roc_auc"].append(_auc(weights, y, p))
    out = {}
    for name, v in per_game.items():
        lo, hi = np.percentile(np.concatenate(boots[name]), q)
        out[name] = (float(v.mean()), float(lo), float(hi))
    auc = float(roc_auc_score(y, p)) if len(set(y)) == 2 else float("nan")
    aucs = np.concatenate(boots["roc_auc"])
    lo, hi = (auc, auc) if np.isnan(auc) else np.nanpercentile(aucs, q)
    out["roc_auc"] = (auc, float(lo), float(hi))
    return out


def reasons(
    rule: Rule, psis: dict[str, float], perf: dict[str, tuple[float, float, float]]
) -> list[str]:
    """Which parts of `rule` fire, given the PSIs and the performance at the rule's alpha."""
    out = [f"A: {f} PSI {v:.3f} >= {rule.psi}" for f, v in psis.items() if v >= rule.psi]
    value, lo, hi = perf["excess_log_loss"]
    if value >= rule.excess_log_loss and lo > 0:
        out.append(f"B: excess log loss {value:.4f} (interval {lo:.4f} to {hi:.4f})")
    value, lo, hi = perf["calibration_in_the_large"]
    if abs(value) >= rule.citl and (lo > 0 or hi < 0):
        out.append(f"C: calibration-in-the-large {value:+.4f} ({lo:+.4f} to {hi:+.4f})")
    return out


def check(
    model: Any,
    reference: pd.DataFrame,
    batch: pd.DataFrame,
    bootstrap: int = BOOTSTRAP,
    seed: int = SEED,
    rule: str = "v1",
) -> dict[str, Any]:
    """The drift report for one batch; `alert` is the pre-registered rule `rule`. The report's
    intervals are 95%; the rule's own (at its alpha) are in its reasons."""
    r = RULES[rule]
    x = list(FEATURES)
    y = batch["blue_win"].to_numpy(float)
    p = model.predict_proba(batch[x])[:, 1]
    perf = performance(y, p, bootstrap, seed)
    ref_y = reference["blue_win"].to_numpy(float)
    ref_p = model.predict_proba(reference[x])[:, 1]
    psis = {f: psi(reference[f].to_numpy(float), batch[f].to_numpy(float)) for f in FEATURES}
    fired = reasons(
        r, psis, perf if r.alpha == 0.05 else performance(y, p, bootstrap, seed, r.alpha)
    )
    enough = len(batch) >= r.min_games
    return {
        "rule": rule,
        "games": len(batch),
        "reference_games": len(reference),
        "verdict": ("alert" if fired else "ok") if enough else "too few games",
        "alert": enough and bool(fired),
        "reasons": fired,
        "feature_psi": {f: round(v, 4) for f, v in psis.items()},
        "performance": {
            k: {"value": _r(v), "ci95": [_r(lo), _r(hi)]} for k, (v, lo, hi) in perf.items()
        },
        "reference_performance": {
            **{k: _r(float(v.mean())) for k, v in _per_game(ref_y, ref_p).items()},
            "roc_auc": _r(float(roc_auc_score(ref_y, ref_p))),
        },
        "blue_win_rate": _r(float(y.mean())),
    }


def _r(v: float) -> float | None:
    return None if np.isnan(v) else round(v, 4)  # nan (AUC of a one-result batch) -> null
