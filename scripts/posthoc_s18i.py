"""S18i post hoc, NOT registered: why the 2026 model's calibration slope is above 1 on 2025.

Every number this writes was asked for after S18i's registered result was seen
(docs/results/calibration-s18i.md). It reuses S18i's data, model, Elo, team-pair clusters,
seeds and 1,000 resamples (scripts/calibration_s18i.py), so its resamples are S18i's.

    uv run --no-sync python scripts/posthoc_s18i.py --json \
        docs/results/calibration-s18i-posthoc.json

League-blind: team ids are used only for Elo and the bootstrap clusters; nothing is reported
per league or team.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import calibration_s18i as s  # scripts/ is on sys.path when run as a script
import joblib
import numpy as np
import pandas as pd

from rift_analytics import drift, elo, etl
from rift_analytics.model import FEATURES, games_from_csv

ROBUST_MIN_GAMES = (20, 40)
SAME_MONTHS_SINCE = "2025-08-01"  # 2026's held-out games start in August
FIRST_HALF_UNTIL = "2025-08-01"
CORE = 1.5  # |logit(p)| below this is "close games" for the split slope


def wfit(x: np.ndarray, y: np.ndarray, w: np.ndarray | None = None) -> np.ndarray:
    """Weighted, unpenalized logistic regression by Newton's method; an intercept is added."""
    X = np.column_stack([np.ones(len(y)), x])
    w = np.ones(len(y)) if w is None else w
    beta = np.zeros(X.shape[1])
    for _ in range(50):
        p = 1 / (1 + np.exp(-(X @ beta)))
        step = np.linalg.solve(X.T @ (X * (w * p * (1 - p))[:, None]), X.T @ (w * (y - p)))
        beta += step
        if np.max(np.abs(step)) < 1e-10:
            break
    return beta


def slope(d: pd.DataFrame, col: str = "lp", w: str | None = None) -> float:
    weights = None if w is None else d[w].to_numpy(float)
    return float(wfit(d[col].to_numpy(float), d["blue_win"].to_numpy(float), weights)[1])


def slopes_with_elo(d: pd.DataFrame, min_games: int) -> tuple[float, float]:
    """(b0, b1) on games where both teams had `min_games` prior games that season."""
    r = d[d["min_prior_games"] >= min_games]
    y = r["blue_win"].to_numpy(float)
    b0 = wfit(r["lp"].to_numpy(float), y)[1]
    b1 = wfit(np.column_stack([r["lp"], r["elo_diff"] / 100]), y)[1]
    return float(b0), float(b1)


def totals(path: Path) -> pd.DataFrame:
    """Total gold at 15 and total kills by 15 (both teams) for every game in a file."""
    t = etl.prepare(etl.read_csv(path)).games
    t = t.assign(
        gold=pd.to_numeric(t["goldat15"], errors="coerce"),
        kills=pd.to_numeric(t["killsat15"], errors="coerce"),
    )
    g = t.groupby("gameid")[["gold", "kills"]].sum(min_count=2)
    return g.rename(columns={"gold": "total_gold_15", "kills": "total_kills_15"}).reset_index()


def stats(d: pd.DataFrame, season: int) -> dict[str, float]:
    """Every resampled statistic of one season's frame `d` (or of a resample of it)."""
    b0, b1 = slopes_with_elo(d, elo.MIN_PRIOR_GAMES)
    out = {
        "slope": slope(d),
        "slope_rescaled": slope(d, "lp_rescaled"),
        "slope_unrated": slope(d[~d["rated"]]),
        "b0": b0,
        "b1": b1,
    }
    for k in ROBUST_MIN_GAMES:
        out[f"b0_min{k}"], out[f"b1_min{k}"] = slopes_with_elo(d, k)
    if season == 2025:
        late = d[d["game_date"] >= pd.Timestamp(SAME_MONTHS_SINCE)]
        out["b0_aug_dec"], out["b1_aug_dec"] = slopes_with_elo(late, elo.MIN_PRIOR_GAMES)
        out["slope_jan_jul"] = slope(d[d["game_date"] < pd.Timestamp(FIRST_HALF_UNTIL)])
        out["slope_aug_dec"] = slope(late)
        out["slope_close"] = slope(d[d["lp"].abs() < CORE])
        out["slope_lopsided"] = slope(d[d["lp"].abs() >= CORE])
    else:
        out["slope_reweighted_to_2025_logit_deciles"] = slope(d, w="w")
    return out


def bootstrap(d: pd.DataFrame, season: int) -> pd.DataFrame:
    """`stats` on S18i's team-pair resamples (same seed, same draws)."""
    codes = pd.factorize(d["cluster"])[0]
    order = np.argsort(codes, kind="stable")
    members = np.split(order, np.flatnonzero(np.diff(codes[order])) + 1)
    rng = np.random.default_rng(s.SEEDS[season])
    return pd.DataFrame(
        [stats(d.iloc[s.cluster_draw(members, rng)], season) for _ in range(s.BOOTSTRAP)]
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", type=Path, required=True)
    args = ap.parse_args()
    meta = json.loads(s.MODEL.with_suffix(".json").read_text(encoding="utf-8"))
    model = joblib.load(s.MODEL)
    x = list(FEATURES)
    games = games_from_csv([s.CSV[2025], s.CSV[2026]])
    tot = pd.concat([totals(s.CSV[2025]), totals(s.CSV[2026])]).drop_duplicates(
        "gameid", keep="last"
    )
    frames: dict[str, pd.DataFrame] = {}
    training, _ = drift.split(games, meta["trained_on_patches"])
    frames["training"] = training
    train_sd = training[x].std()
    seasons: dict[int, pd.DataFrame] = {}
    for season, (since, until) in s.DATES.items():
        _, batch = drift.split(games, meta["trained_on_patches"], since=since, until=until)
        p = model.predict_proba(batch[x])[:, 1]
        d = s.season_frame(batch, p, s.season_results(s.CSV[season], since, until))
        d = d.merge(batch[["gameid", "game_date", *x]], on="gameid", validate="1:1")
        # Each feature scaled to the training games' spread; no result is used.
        scaled = d[x] * (train_sd / d[x].std())
        q = np.clip(model.predict_proba(scaled)[:, 1], 1e-6, 1 - 1e-6)
        d["lp_rescaled"] = np.log(q / (1 - q))
        seasons[season] = d
        frames[str(season)] = d

    def logit(f: pd.DataFrame) -> np.ndarray:
        q = np.clip(model.predict_proba(f[x])[:, 1], 1e-6, 1 - 1e-6)
        return np.log(q / (1 - q))

    # 2026 held-out reweighted so its logit(p) deciles hold 2025's shares (10% each).
    cuts = np.quantile(seasons[2025]["lp"], np.linspace(0, 1, 11)[1:-1])
    bins = np.searchsorted(cuts, seasons[2026]["lp"], side="right")
    share = np.bincount(bins, minlength=10) / len(bins)
    seasons[2026]["w"] = 0.1 / share[bins]

    spread: dict[str, Any] = {}
    for name, f in (
        ("2025", frames["2025"]),
        ("training", training),
        ("2026_held_out", frames["2026"]),
    ):
        t = f[["gameid"]].merge(tot, on="gameid", how="left")
        spread[name] = {
            "games": len(f),
            **{f"sd_{k}": round(float(f[k].std()), 2) for k in x},
            "sd_logit_p": round(float(np.std(logit(f), ddof=1)), 4),
            "mean_total_gold_15": round(float(t["total_gold_15"].mean()), 1),
            "mean_total_kills_15": round(float(t["total_kills_15"].mean()), 2),
            "games_without_totals": int(t["total_gold_15"].isna().sum()),
        }

    out: dict[str, Any] = {
        "post_hoc": "every number here is post hoc, not registered",
        "bootstrap": s.BOOTSTRAP,
        "seeds": {str(k): v for k, v in s.SEEDS.items()},
        "feature_spread": spread,
        "seasons": {},
    }
    boots = {}
    for season, d in seasons.items():
        point = stats(d, season)
        boots[season] = b = bootstrap(d, season)
        out["seasons"][str(season)] = {
            "games": len(d),
            "unrated_games": int((~d["rated"]).sum()),
            **{
                f"rated_games_min{k}": int((d["min_prior_games"] >= k).sum())
                for k in ROBUST_MIN_GAMES
            },
            **(
                {
                    "rated_games_aug_dec": int(
                        ((d["game_date"] >= pd.Timestamp(SAME_MONTHS_SINCE)) & d["rated"]).sum()
                    ),
                    "games_jan_jul": int((d["game_date"] < pd.Timestamp(FIRST_HALF_UNTIL)).sum()),
                    "games_close": int((d["lp"].abs() < CORE).sum()),
                }
                if season == 2025
                else {}
            ),
            **{k: {"value": round(v, 4), "ci95": s.ci(b[k].to_numpy())} for k, v in point.items()},
        }
        print(season, out["seasons"][str(season)])
    p25, p26 = out["seasons"]["2025"], out["seasons"]["2026"]

    def gap(a: str, b: str) -> dict[str, Any]:
        """2025's `a` minus 2026's `b`, paired by resample as in S18i."""
        return {
            "value": round(p25[a]["value"] - p26[b]["value"], 4),
            "ci95": s.ci((boots[2025][a] - boots[2026][b]).to_numpy()),
        }

    shrink = (boots[2025]["b0"] - boots[2026]["b0"]) - (boots[2025]["b1"] - boots[2026]["b1"])
    out["differences_2025_minus_2026"] = {
        "slope_rescaled": gap("slope_rescaled", "slope_rescaled"),
        "D0_minus_D1": {
            "value": round(
                (p25["b0"]["value"] - p26["b0"]["value"])
                - (p25["b1"]["value"] - p26["b1"]["value"]),
                4,
            ),
            "ci95": s.ci(shrink.to_numpy()),
        },
        **{f"D0_min{k}": gap(f"b0_min{k}", f"b0_min{k}") for k in ROBUST_MIN_GAMES},
        **{f"D1_min{k}": gap(f"b1_min{k}", f"b1_min{k}") for k in ROBUST_MIN_GAMES},
        "D0_same_months": gap("b0_aug_dec", "b0"),
        "D1_same_months": gap("b1_aug_dec", "b1"),
    }
    print(out["differences_2025_minus_2026"], spread)
    args.json.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
