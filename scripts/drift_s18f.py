"""S18f: the drift check measured on 2026, as pre-registered in docs/prereg-s18f-drift.md.

Reads the raw CSV (no database): the production model against each held-out patch, each
month of the held-out games and all of them together; then 200 random batches of 300
held-out games, as drawn (false alarms) and broken on purpose (power).

    uv run python scripts/drift_s18f.py --json docs/results/drift-s18f.json
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from rift_analytics import drift
from rift_analytics.model import FEATURES, evaluate, games_from_csv, make_models

CSV = Path("data/raw/2026_LoL_esports_match_data_from_OraclesElixir.csv")
BATCHES, BATCH_GAMES = 200, 300

Break = Callable[[pd.DataFrame, np.random.Generator], pd.DataFrame]


def scale_gold(factor: float) -> Break:
    return lambda b, rng: b.assign(gold_diff_15=b["gold_diff_15"] * factor)


def flip_results(share: float) -> Break:
    def f(b: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
        b = b.copy()
        i = rng.choice(len(b), round(share * len(b)), replace=False)
        b.iloc[i, b.columns.get_loc("blue_win")] = 1 - b["blue_win"].iloc[i]
        return b

    return f


def cut_blue_wins(share: float) -> Break:
    def f(b: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
        b = b.copy()
        wins = np.flatnonzero(b["blue_win"].to_numpy() == 1)
        i = rng.choice(wins, round(share * len(wins)), replace=False)
        b.iloc[i, b.columns.get_loc("blue_win")] = 0
        return b

    return f


BREAKS: dict[str, Break] = {
    "none": lambda b, rng: b,
    "gold x1.25": scale_gold(1.25),
    "gold x1.5": scale_gold(1.5),
    "gold x2": scale_gold(2.0),
    "results flipped 5%": flip_results(0.05),
    "results flipped 10%": flip_results(0.10),
    "results flipped 20%": flip_results(0.20),
    "blue wins cut 10%": cut_blue_wins(0.10),
    "blue wins cut 20%": cut_blue_wins(0.20),
}


def summary(r: dict[str, Any]) -> dict[str, Any]:
    keep = ("games", "verdict", "reasons", "feature_psi", "blue_win_rate")
    return {k: r[k] for k in keep} | {"performance": r["performance"]}


def power(
    model: Any,
    reference: pd.DataFrame,
    held_out: pd.DataFrame,
    breaks: dict[str, Break],
    size: int = BATCH_GAMES,
) -> dict[str, Any]:
    draws = np.random.default_rng(18)
    batches = [draws.choice(len(held_out), size, replace=False) for _ in range(BATCHES)]
    out = {}
    for name, brk in breaks.items():
        rng = np.random.default_rng(19)  # the same breaks of the same batches for every run
        alerts, fired = 0, Counter[str]()
        excess, citl, gold_psi = [], [], []
        for i in batches:
            r = drift.check(model, reference, brk(held_out.iloc[i].reset_index(drop=True), rng))
            alerts += r["alert"]
            fired.update(sorted({reason[0] for reason in r["reasons"]}))
            excess.append(r["performance"]["excess_log_loss"]["value"])
            citl.append(r["performance"]["calibration_in_the_large"]["value"])
            gold_psi.append(r["feature_psi"]["gold_diff_15"])
        out[name] = {
            "alerts": alerts,
            "batches": len(batches),
            "alert_rate": round(alerts / len(batches), 3),
            "batches_where_each_rule_fired": {k: fired[k] for k in "ABC"},
            "median_excess_log_loss": round(float(np.median(excess)), 4),
            "median_calibration_in_the_large": round(float(np.median(citl)), 4),
            "median_gold_psi": round(float(np.median(gold_psi)), 4),
        }
        print(size, name, out[name]["alert_rate"], dict(fired))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--csv", type=Path, default=CSV)
    ap.add_argument("--model", type=Path, default=Path("models/oe2026/win15.joblib"))
    ap.add_argument("--json", type=Path, required=True)
    args = ap.parse_args()
    meta = json.loads(args.model.with_suffix(".json").read_text(encoding="utf-8"))
    model = joblib.load(args.model)
    games = games_from_csv([args.csv])
    reference, held_out = drift.split(games, meta["trained_on_patches"])

    # The CSV path must give the games the model was trained and scored on (through the DB).
    x = list(FEATURES)
    refit = make_models()["logistic_regression"].fit(reference[x], reference["blue_win"])
    p_saved = model.predict_proba(held_out[x])[:, 1]
    test = evaluate(held_out["blue_win"].to_numpy(), p_saved)
    reproduces = {
        "reference_games": len(reference),
        "held_out_games": len(held_out),
        "held_out_patches": sorted(held_out["patch"].unique()),
        "max_abs_prediction_difference_refit_vs_saved": float(
            np.abs(refit.predict_proba(held_out[x])[:, 1] - p_saved).max()
        ),
        "held_out_log_loss": test["log_loss"],
        "saved_test_log_loss": meta["test_metrics"]["log_loss"],
    }
    assert reproduces["held_out_patches"] == sorted(meta["test_patches"]), reproduces
    assert reproduces["held_out_log_loss"] == reproduces["saved_test_log_loss"], reproduces

    month = held_out["game_date"].dt.strftime("%Y-%m")
    windows = {
        "patches": {
            p: summary(drift.check(model, reference, held_out[held_out["patch"] == p]))
            for p in meta["test_patches"]
        },
        "months": {
            m: summary(drift.check(model, reference, held_out[month == m]))
            for m in sorted(month.unique())
        },
        "all_held_out": summary(drift.check(model, reference, held_out)),
    }
    res = {
        "prereg": "docs/prereg-s18f-drift.md",
        "rule": {
            "psi_alert": drift.RULES["v1"].psi,
            "excess_log_loss_alert": drift.RULES["v1"].excess_log_loss,
            "calibration_in_the_large_alert": drift.RULES["v1"].citl,
            "min_games": drift.RULES["v1"].min_games,
            "bootstrap": drift.BOOTSTRAP,
            "seed": drift.SEED,
        },
        "model": args.model.as_posix(),
        "trained_on_patches": meta["trained_on_patches"],
        "reproduces": reproduces,
        "windows": windows,
        "power": {
            "batches": BATCHES,
            "batch_games": BATCH_GAMES,
            "drawn_from": "the held-out games, without replacement within a batch (seed 18)",
            "break_seed": 19,
            "by_break": power(model, reference, held_out, BREAKS),
        },
        # Post hoc (not in the pre-registration): how the false-alarm rate depends on the
        # batch size: unchanged batches drawn the same way (seed 18) at other sizes.
        "post_hoc_false_alarms_by_batch_size": {
            n: power(model, reference, held_out, {"none": BREAKS["none"]}, n)["none"]
            for n in (100, 200, 300, 600, 1000)
        },
    }
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n")
    for kind in ("patches", "months"):
        for k, r in windows[kind].items():
            print(kind, k, r["games"], r["verdict"], r["reasons"])
    print("all", windows["all_held_out"]["verdict"], windows["all_held_out"]["reasons"])


if __name__ == "__main__":
    main()
