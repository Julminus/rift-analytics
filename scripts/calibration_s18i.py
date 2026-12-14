"""S18i: the 2026 model's calibration slope on 2025 and on 2026's held-out games, with and
without pre-game team strength, as pre-registered in docs/prereg-s18i-calibration-2025.md.

    uv run --no-sync python scripts/calibration_s18i.py --json docs/results/calibration-s18i.json

League-blind: team ids are used only for Elo and the bootstrap clusters; nothing is reported
per league or team.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from analysis_s18 import logit_fit  # scripts/ is on sys.path when run as a script

from rift_analytics import drift, elo, etl
from rift_analytics.model import FEATURES, games_from_csv

RAW = Path("data/raw")
CSV = {s: RAW / f"{s}_LoL_esports_match_data_from_OraclesElixir.csv" for s in (2025, 2026)}
MODEL = Path("models/oe2026/win15.joblib")
DATES = {2025: ("2025-01-01", "2026-01-01"), 2026: ("2026-01-01", "2027-01-01")}
EXPECTED_GAMES = {2025: 9_224, 2026: 2_312}
SEEDS = {2025: 18, 2026: 19}
BOOTSTRAP = 1_000


def pair(a: pd.Series, b: pd.Series) -> pd.Series:
    """The two teams of a game as one key, whichever side each played."""
    a, b = a.astype(str), b.astype(str)
    return (a.where(a < b, b) + " | " + b.where(a < b, a)).rename("cluster")


def season_results(path: Path, since: str, until: str) -> pd.DataFrame:
    """Every game with a result in one season's file, partial ones too (as S18b's Elo):
    gameid, game_date, blue, red, blue_win, the input of `elo.elo_before`."""
    t = etl.prepare(etl.read_csv(path)).games
    when = t["date"]
    b = t[t["side"].eq("Blue") & (when >= pd.Timestamp(since)) & (when < pd.Timestamp(until))]
    out = pd.DataFrame(
        {
            "gameid": b["gameid"],
            "game_date": b["date"],
            "blue": b["team_id"],
            "red": b["opponent_team_id"],
            "blue_win": pd.to_numeric(b["result"], errors="coerce"),
        }
    )
    return out.dropna(subset=["red", "blue_win"]).reset_index(drop=True)


def season_frame(batch: pd.DataFrame, p: np.ndarray, results: pd.DataFrame) -> pd.DataFrame:
    """One row per game of `batch`: result, logit(p), Elo difference before the game, whether
    both teams were rated, and its team-pair cluster."""
    p = np.clip(p, 1e-6, 1 - 1e-6)  # as drift.py
    # elo_before re-sorts and re-indexes, so the clusters join on gameid, not on position
    clusters = results[["gameid"]].assign(cluster=pair(results["blue"], results["red"]))
    before = elo.elo_before(results).merge(clusters, on="gameid", validate="1:1")
    d = (
        batch[["gameid", "blue_win"]]
        .assign(lp=np.log(p / (1 - p)))
        .merge(before, on="gameid", how="left", validate="1:1")
    )
    if d["cluster"].isna().any():
        raise ValueError(f"{int(d['cluster'].isna().sum())} games have no teams in their file")
    d["rated"] = d["min_prior_games"] >= elo.MIN_PRIOR_GAMES
    return d


def fits(y: np.ndarray, lp: np.ndarray, elo_diff: np.ndarray, rated: np.ndarray) -> list[float]:
    """[a, b] on all games; b0 (no Elo), b1 and c (with Elo per 100) on rated games."""
    one = np.ones(len(y))
    (a, b), _, _ = logit_fit(np.column_stack([one, lp]), y)
    r = rated
    (_, b0), _, _ = logit_fit(np.column_stack([one[r], lp[r]]), y[r])
    (_, b1, c), _, _ = logit_fit(np.column_stack([one[r], lp[r], elo_diff[r] / 100]), y[r])
    return [float(a), float(b), float(b0), float(b1), float(c)]


STATS = ["intercept", "slope", "slope_rated_without_elo", "slope_rated_with_elo", "elo_per_100"]


def cluster_draw(members: list[np.ndarray], rng: np.random.Generator) -> np.ndarray:
    """Row indices of one cluster bootstrap resample: as many clusters as there are, drawn
    with replacement, each with all its games."""
    return np.concatenate([members[k] for k in rng.integers(0, len(members), len(members))])


def bootstrap(d: pd.DataFrame, seed: int, n: int = BOOTSTRAP) -> dict[str, np.ndarray]:
    """Every statistic on `n` team-pair cluster resamples, and the slope on `n` game-level
    ones (same seed, its own generator), for comparison."""
    y, lp = d["blue_win"].to_numpy(float), d["lp"].to_numpy(float)
    ed, rated = d["elo_diff"].to_numpy(float), d["rated"].to_numpy(bool)
    codes = pd.factorize(d["cluster"])[0]
    order = np.argsort(codes, kind="stable")
    members = np.split(order, np.flatnonzero(np.diff(codes[order])) + 1)
    rng = np.random.default_rng(seed)
    rows = []
    for _ in range(n):
        i = cluster_draw(members, rng)
        rows.append(fits(y[i], lp[i], ed[i], rated[i]))
    out = dict(zip(STATS, np.array(rows).T, strict=True))
    one, games = np.ones(len(y)), np.random.default_rng(seed)
    slopes = []
    for _ in range(n):
        i = games.integers(0, len(y), len(y))
        slopes.append(logit_fit(np.column_stack([one, lp[i]]), y[i])[0][1])
    out["slope_game_level"] = np.array(slopes)
    return out


def ci(boots: np.ndarray) -> list[float]:
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return [round(float(lo), 4), round(float(hi), 4)]


def q1(lo: float, hi: float) -> str:
    """The registered reading of a calibration slope's interval."""
    if lo > 1:
        return "under-confident"
    if hi < 1:
        return "over-confident"
    return "slope not shown to differ from 1"


def q1_between(lo: float, hi: float) -> str:
    """The registered reading of the interval of slope(2025) - slope(2026)."""
    if lo > 0:
        return "more under-confident on 2025 than on 2026's held-out games"
    if hi < 0:
        return "less under-confident on 2025 than on 2026's held-out games"
    return "not shown to differ between seasons"


def q2(d0: float, d0_ci: list[float], d1: float, d1_ci: list[float]) -> str:
    """The registered reading of question 2, from D0 and D1 (rated games, 2025 - 2026)."""
    if not d0_ci[0] > 0:
        return "can't be answered here: no 2025-specific gap on rated games"
    if d1_ci[0] > 0 and d1 >= d0 / 2:
        return "the gap persists after team strength"
    if d1_ci[0] <= 0 and d1 <= d0 / 2:
        return "the gap is mostly explained by team strength"
    return "partly explained, inconclusive"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", type=Path, required=True)
    args = ap.parse_args()
    meta = json.loads(MODEL.with_suffix(".json").read_text(encoding="utf-8"))
    model = joblib.load(MODEL)
    games = games_from_csv([CSV[2025], CSV[2026]])  # as S18h's 2025 run read them
    out: dict[str, Any] = {
        "prereg": "docs/prereg-s18i-calibration-2025.md",
        "model_sha256": sha256(MODEL),
        "csv_sha256": {str(s): sha256(p) for s, p in CSV.items()},
        "bootstrap": BOOTSTRAP,
        "seeds": {str(s): v for s, v in SEEDS.items()},
        "min_prior_games": elo.MIN_PRIOR_GAMES,
        "elo_k": elo.K,
        "seasons": {},
    }
    boots: dict[int, dict[str, np.ndarray]] = {}
    for season, (since, until) in DATES.items():
        _, batch = drift.split(games, meta["trained_on_patches"], since=since, until=until)
        if len(batch) != EXPECTED_GAMES[season]:
            raise SystemExit(f"{season}: {len(batch)} games, registered {EXPECTED_GAMES[season]}")
        p = model.predict_proba(batch[list(FEATURES)])[:, 1]
        d = season_frame(batch, p, season_results(CSV[season], since, until))
        y, lp = d["blue_win"].to_numpy(float), d["lp"].to_numpy(float)
        ed, rated = d["elo_diff"].to_numpy(float), d["rated"].to_numpy(bool)
        point = dict(zip(STATS, fits(y, lp, ed, rated), strict=True))
        boots[season] = b = bootstrap(d, SEEDS[season])
        out["seasons"][str(season)] = {
            "games": len(d),
            "rated_games": int(rated.sum()),
            "clusters": int(d["cluster"].nunique()),
            **{k: {"value": round(v, 4), "ci95": ci(b[k])} for k, v in point.items()},
            "slope_ci95_game_level": ci(b["slope_game_level"]),
            "reading": q1(*ci(b["slope"])),
            "described_on_rated_games": {
                "sd_elo_diff": round(float(ed[rated].std()), 2),
                "sd_logit_p": round(float(lp[rated].std()), 4),
                "corr_elo_diff_logit_p": round(float(np.corrcoef(ed[rated], lp[rated])[0, 1]), 4),
            },
        }
        print(season, out["seasons"][str(season)])
    s25, s26 = out["seasons"]["2025"], out["seasons"]["2026"]

    def diff(key: str) -> dict[str, Any]:
        return {
            "value": round(s25[key]["value"] - s26[key]["value"], 4),
            "ci95": ci(boots[2025][key] - boots[2026][key]),
        }

    out["differences_2025_minus_2026"] = {
        "slope": diff("slope"),
        "D0_slope_rated_without_elo": diff("slope_rated_without_elo"),
        "D1_slope_rated_with_elo": diff("slope_rated_with_elo"),
    }
    dd = out["differences_2025_minus_2026"]
    d0, d1 = dd["D0_slope_rated_without_elo"], dd["D1_slope_rated_with_elo"]
    out["readings"] = {
        "q1_2025": s25["reading"],
        "q1_2026_held_out": s26["reading"],
        "q1_between_seasons": q1_between(*dd["slope"]["ci95"]),
        "q2": q2(d0["value"], d0["ci95"], d1["value"], d1["ci95"]),
    }
    print(out["differences_2025_minus_2026"], out["readings"])
    args.json.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
