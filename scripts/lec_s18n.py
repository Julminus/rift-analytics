"""S18n: does the LEC hypothesis from 2026 hold on 2025? As pre-registered in
docs/prereg-s18n-lec-2025.md.

    uv run --no-sync python scripts/lec_s18n.py --year 2025 \
        --json docs/results/lec-s18n/lec-2025.json

The same measurements as ANALYSIS.md section 2 (scripts/analysis_s18.py's `comebacks` and
`by_league`, called unchanged), read from the CSV instead of the database, on the games
dated in the season, plus two one-sided permutation tests of LEC against every other game:
H1, LEC's comeback rate from 2,000+ gold down at 15 is higher; H2, LEC's gold-lead slope
(log-odds per 1,000 gold at 15) is lower. Holm over the two. Each difference also gets a
95% interval from a team-pair cluster bootstrap, drawn inside LEC and inside the rest. It
refuses a file whose sha256 isn't the registered one and an output file that already
exists (one run).
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from analysis_s18 import (
    MIN_COMEBACK_GAMES,
    MIN_LEAGUE_GAMES,
    by_league,
    comebacks,
    logit_fit,
)
from calibration_s18i import cluster_draw, pair, season_results

from rift_analytics.model import games_from_csv

RAW = Path("data/raw")
SHA256 = {
    2025: "882245414e94e13a9c70f14ed1047a36bffe2279f29526bffe884130d4aaf592",
    2026: "37833c6e53d612220c52b48a7ef27ad92e8cc11bf74478850cd7daad4d5d2d3a",
}
LEAGUE = "LEC"
BEHIND = 2000  # as analysis_s18.comebacks
PERMUTATIONS = 10_000
SEEDS = {"h1": 18, "h2": 19}
BOOTSTRAP = 2_000
CLUSTER_SEEDS = {"h1": 20, "h2": 21}
ALPHA = 0.05
CONTRA = 0.025  # opposite direction, one-sided, unadjusted


def season_games(path: Path, year: int) -> pd.DataFrame:
    """analysis_s18's rows (complete games with all four 15-minute values and a result, blue's
    view) from the CSV, dated in `year`: gameid, game_date, league, gold15, blue_win,
    game_length_s, and its team-pair cluster (as calibration_s18i's)."""
    since, until = f"{year}-01-01", f"{year + 1}-01-01"
    g = games_from_csv([path])
    g = g[(g.game_date >= pd.Timestamp(since)) & (g.game_date < pd.Timestamp(until))]
    meta = pd.read_csv(
        path,
        usecols=["gameid", "league", "gamelength"],
        dtype={"gameid": "string", "league": "string"},
        keep_default_na=False,
        na_values=[""],
    ).drop_duplicates("gameid")
    teams = season_results(path, since, until)
    clusters = teams[["gameid"]].assign(cluster=pair(teams["blue"], teams["red"]))
    g = g.merge(meta, on="gameid", how="left", validate="1:1")
    g = g.merge(clusters, on="gameid", how="left", validate="1:1")
    if g.cluster.isna().any():
        raise ValueError(f"{int(g.cluster.isna().sum())} games have no teams in their file")
    return pd.DataFrame(
        {
            "gameid": g.gameid,
            "game_date": g.game_date,
            "league": g.league,
            "gold15": g.gold_diff_15.astype(float),
            "blue_win": g.blue_win.astype(int),
            "game_length_s": g.gamelength.astype(float),
            "cluster": g.cluster,
        }
    ).reset_index(drop=True)


def comeback_diff(behind: pd.DataFrame, league: str = LEAGUE) -> float:
    """The league's comeback rate minus everyone else's, on games with a 2,000+ lead."""
    cb = (behind.gold15 > 0) != (behind.blue_win == 1)
    mine = behind.league == league
    return float(cb[mine].mean() - cb[~mine].mean())


def _slope(x: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    beta, se, _ = logit_fit(np.column_stack([np.ones(len(x)), x]), y)
    return float(beta[1]), float(se[1])


def slope_diff(g: pd.DataFrame, league: str = LEAGUE) -> float:
    """The league's slope of win ~ gold at 15 minus that of all other games pooled."""
    x, y = (g.gold15 / 1000).to_numpy(), g.blue_win.to_numpy(float)
    mine = (g.league == league).to_numpy()
    return _slope(x[mine], y[mine])[0] - _slope(x[~mine], y[~mine])[0]


def cluster_ci(
    g: pd.DataFrame,
    stat: Callable[[pd.DataFrame], float],
    seed: int,
    league: str = LEAGUE,
    draws: int = BOOTSTRAP,
) -> list[float]:
    """95% percentile interval of `stat` over team-pair cluster resamples, drawn separately
    inside the league and inside the rest (so each resample keeps both groups)."""
    groups = []
    for mask in ((g.league == league).to_numpy(), (g.league != league).to_numpy()):
        idx = np.flatnonzero(mask)
        codes = pd.factorize(g.cluster.to_numpy()[idx])[0]
        order = np.argsort(codes, kind="stable")
        groups.append(np.split(idx[order], np.flatnonzero(np.diff(codes[order])) + 1))
    rng = np.random.default_rng(seed)
    vals = [
        stat(g.iloc[np.concatenate([cluster_draw(m, rng) for m in groups])]) for _ in range(draws)
    ]
    lo, hi = np.percentile(vals, [2.5, 97.5])
    return [round(float(lo), 4), round(float(hi), 4)]


def comeback_test(
    g: pd.DataFrame,
    league: str = LEAGUE,
    perms: int = PERMUTATIONS,
    draws: int = BOOTSTRAP,
) -> dict[str, Any]:
    """H1: among games with a 2,000+ gold lead at 15, the trailing team wins more often in
    `league` than in all other games. The league's labels are permuted over those games."""
    behind = g[g.gold15.abs() >= BEHIND].reset_index(drop=True)
    cb = ((behind.gold15 > 0) != (behind.blue_win == 1)).to_numpy()
    mine = (behind.league == league).to_numpy()
    n, k = int(mine.sum()), int(cb[mine].sum())
    big_n, total = len(cb), int(cb.sum())
    rng = np.random.default_rng(SEEDS["h1"])
    # with n fixed, the difference in rates rises with the league's count, so compare counts
    ks = np.array([int(cb[rng.permutation(big_n)[:n]].sum()) for _ in range(perms)])
    return {
        "league_games": n,
        "league_comebacks": k,
        "league_rate": round(k / n, 4),
        "others_games": big_n - n,
        "others_comebacks": total - k,
        "others_rate": round((total - k) / (big_n - n), 4),
        "difference": round(comeback_diff(behind, league), 4),
        "p_predicted": (1 + int((ks >= k).sum())) / (perms + 1),
        "p_opposite": (1 + int((ks <= k).sum())) / (perms + 1),
        "permutations": perms,
        "seed": SEEDS["h1"],
        "cluster_ci95": cluster_ci(
            behind, lambda d: comeback_diff(d, league), CLUSTER_SEEDS["h1"], league, draws
        ),
        "cluster_draws": draws,
        "cluster_seed": CLUSTER_SEEDS["h1"],
    }


def slope_test(
    g: pd.DataFrame,
    league: str = LEAGUE,
    perms: int = PERMUTATIONS,
    draws: int = BOOTSTRAP,
) -> dict[str, Any]:
    """H2: the slope of win ~ gold at 15 (per 1,000, blue's view, own intercept) is lower in
    `league` than in all other games pooled. The league's labels are permuted over all games."""
    x, y = (g.gold15 / 1000).to_numpy(), g.blue_win.to_numpy(float)
    mine = (g.league == league).to_numpy()
    n = int(mine.sum())
    (s_l, se_l), (s_o, se_o) = _slope(x[mine], y[mine]), _slope(x[~mine], y[~mine])
    obs = s_l - s_o
    rng = np.random.default_rng(SEEDS["h2"])
    diffs = np.empty(perms)
    for i in range(perms):
        m = np.zeros(len(x), bool)
        m[rng.permutation(len(x))[:n]] = True
        diffs[i] = _slope(x[m], y[m])[0] - _slope(x[~m], y[~m])[0]
    return {
        "league_games": n,
        "league_slope": round(s_l, 4),
        "league_slope_se": round(se_l, 4),
        "others_games": len(x) - n,
        "others_slope": round(s_o, 4),
        "others_slope_se": round(se_o, 4),
        "difference": round(obs, 4),
        "p_predicted": (1 + int((diffs <= obs).sum())) / (perms + 1),
        "p_opposite": (1 + int((diffs >= obs).sum())) / (perms + 1),
        "permutations": perms,
        "seed": SEEDS["h2"],
        "cluster_ci95": cluster_ci(
            g.reset_index(drop=True),
            lambda d: slope_diff(d, league),
            CLUSTER_SEEDS["h2"],
            league,
            draws,
        ),
        "cluster_draws": draws,
        "cluster_seed": CLUSTER_SEEDS["h2"],
    }


def holm(p: dict[str, float], alpha: float = ALPHA) -> dict[str, bool]:
    """Holm's step-down over the hypotheses' p-values: which are rejected."""
    out = dict.fromkeys(p, False)
    for i, h in enumerate(sorted(p, key=lambda h: p[h])):
        if p[h] > alpha / (len(p) - i):
            break
        out[h] = True
    return out


def reading(supported: dict[str, bool], contradicted: dict[str, bool]) -> str:
    """The registered overall reading of the two hypotheses."""
    s, c = sum(supported.values()), sum(contradicted.values())
    if s == 2:
        return "replicates"
    if s == 1:
        return "mixed" if c else "partly replicates"
    return "contradicted" if c else "not shown"


def rank(rows: list[dict[str, Any]], key: str, league: str, high_first: bool) -> dict[str, Any]:
    """The league's rank (1 = the 2026 extreme) among the eligible leagues, descriptive."""
    names = [r["league"] for r in sorted(rows, key=lambda r: r[key], reverse=high_first)]
    return {
        "eligible_leagues": len(names),
        "rank": names.index(league) + 1 if league in names else None,
        "chance_of_rank_1": round(1 / len(names), 4) if names else None,
    }


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def analyse(g: pd.DataFrame, perms: int = PERMUTATIONS, draws: int = BOOTSTRAP) -> dict[str, Any]:
    if not (g.league == LEAGUE).any():
        return {"reading": "not testable", "why": f"no {LEAGUE} games"}
    h1, h2 = comeback_test(g, perms=perms, draws=draws), slope_test(g, perms=perms, draws=draws)
    supported = holm({"h1": h1["p_predicted"], "h2": h2["p_predicted"]})
    contradicted = {h: r["p_opposite"] <= CONTRA for h, r in (("h1", h1), ("h2", h2))}
    # the qualifier: does the cluster interval lie wholly on the side the test found?
    side = {"h1": 1, "h2": -1}  # the predicted sign of each difference
    cluster_agrees = {}
    for h, r in (("h1", h1), ("h2", h2)):
        lo, hi = r["cluster_ci95"]
        if supported[h]:
            cluster_agrees[h] = lo > 0 if side[h] > 0 else hi < 0
        elif contradicted[h]:
            cluster_agrees[h] = hi < 0 if side[h] > 0 else lo > 0
        else:
            cluster_agrees[h] = None
    cb, bl = comebacks(g), by_league(g)
    return {
        "h1_comebacks": h1,
        "h2_slope": h2,
        "supported_holm": supported,
        "contradicted": contradicted,
        "cluster_interval_agrees": cluster_agrees,
        "reading": reading(supported, contradicted),
        "descriptive": {
            "comeback_rank": rank(cb["leagues"], "rate", LEAGUE, high_first=True),
            "slope_rank": rank(bl["leagues"], "log_odds_per_1000", LEAGUE, high_first=False),
            "comebacks": cb,
            "by_league": bl,
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--year", type=int, choices=sorted(SHA256), required=True)
    ap.add_argument("--json", type=Path, required=True)
    args = ap.parse_args()
    if args.json.exists():
        raise SystemExit(f"{args.json} exists: the registered run happens once")
    path = RAW / f"{args.year}_LoL_esports_match_data_from_OraclesElixir.csv"
    digest = sha256(path)
    if digest != SHA256[args.year]:
        raise SystemExit(f"{path} sha256 {digest} is not the registered {SHA256[args.year]}")
    g = season_games(path, args.year)
    res = {
        "input": {"file": path.name, "sha256": digest},
        "games": len(g),
        "leagues": int(g.league.nunique()),
        "min_comeback_games": MIN_COMEBACK_GAMES,
        "min_league_games": MIN_LEAGUE_GAMES,
        **analyse(g),
    }
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: res[k] for k in ("games", "reading")}))


if __name__ == "__main__":
    main()
