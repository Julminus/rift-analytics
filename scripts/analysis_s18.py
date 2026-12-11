"""The numbers and charts behind ANALYSIS.md, from whatever year is loaded.

    uv run python scripts/analysis_s18.py \
        --json docs/results/analysis-s18.json --img docs/img

It reads the database the CLI does ($RIFT_DATABASE_URL, else the compose Postgres).
Every number ANALYSIS.md quotes comes from the JSON this writes; the charts go to
docs/img/s18-*.png. One row per complete game, from blue's point of view (as the model).
Intervals are 95%: Wilson for rates, the inverse Hessian for logistic coefficients, and a
seeded bootstrap for ratios of coefficients.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats
from sqlalchemy import create_engine, text

from rift_analytics.db import database_url

Z = 1.959963984540054
MIN_LEAGUE_GAMES = 250  # leagues with fewer games get intervals too wide to compare
MIN_COMEBACK_GAMES = 60  # games behind by 2k+ needed before a league's comeback rate is shown
BOOTSTRAP = 1000

# Every game with a result, partial ones too, for the Elo ratings (docs/prereg-s18b-...).
ALL_RESULTS = """
select b.gameid, b.game_date, b.team_key as blue, r.team_key as red, b.result::int as blue_win
from fact_game as b
join fact_game as r on r.gameid = b.gameid and r.side = 'Red'
where b.side = 'Blue' and b.result is not null
order by b.game_date, b.gameid
"""

GAMES = """
select
    b.gameid,
    b.game_date,
    l.league_name as league,
    p.patch,
    b.golddiffat15 as gold15,
    b.xpdiffat15 as xp15,
    b.csdiffat15 as cs15,
    b.killsat15 - r.killsat15 as kills15,
    b.first_dragon::int as blue_first_dragon,
    r.first_dragon::int as red_first_dragon,
    b.first_blood::int as blue_first_blood,
    b.game_length_s,
    b.playoffs,
    b.result::int as blue_win
from fact_game as b
join fact_game as r on r.gameid = b.gameid and r.side = 'Red'
join dim_league as l on l.league_key = b.league_key
left join dim_patch as p on p.patch_key = b.patch_key
where b.side = 'Blue'
  and b.data_completeness = 'complete'
  and b.golddiffat15 is not null and b.xpdiffat15 is not null and b.csdiffat15 is not null
  and b.killsat15 is not null and r.killsat15 is not null
  and b.result is not null
order by b.game_date, b.gameid
"""


FILE_COUNTS = """
select
    count(*) as games,
    count(*) filter (where b.data_completeness = 'partial') as partial,
    count(*) filter (
        where b.data_completeness = 'complete'
          and (b.golddiffat15 is null or b.xpdiffat15 is null or b.csdiffat15 is null
               or b.killsat15 is null or r.killsat15 is null)
    ) as complete_without_15
from fact_game as b
join fact_game as r on r.gameid = b.gameid and r.side = 'Red'
where b.side = 'Blue'
"""


def wilson(wins: int, n: int) -> tuple[float, float]:
    """95% Wilson score interval for wins/n."""
    if n == 0:
        return (math.nan, math.nan)
    p = wins / n
    centre = (p + Z * Z / (2 * n)) / (1 + Z * Z / n)
    half = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / (1 + Z * Z / n)
    return (centre - half, centre + half)


def logit_fit(
    X: np.ndarray, y: np.ndarray, iters: int = 50
) -> tuple[np.ndarray, np.ndarray, float]:
    """Unpenalized logistic regression by Newton's method: (coefficients, standard errors,
    log likelihood). X must already hold an intercept column."""
    beta = np.zeros(X.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-(X @ beta)))
        hess = X.T @ (X * (p * (1 - p))[:, None])
        step = np.linalg.solve(hess, X.T @ (y - p))
        beta += step
        if np.max(np.abs(step)) < 1e-10:
            break
    p = np.clip(1 / (1 + np.exp(-(X @ beta))), 1e-12, 1 - 1e-12)
    hess = X.T @ (X * (p * (1 - p))[:, None])
    se = np.sqrt(np.diag(np.linalg.inv(hess)))
    ll = float(np.sum(y * np.log(p) + (1 - y) * np.log(1 - p)))
    return beta, se, ll


def sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def rate(wins: int, n: int) -> dict[str, Any]:
    lo, hi = wilson(wins, n)
    return {
        "games": n,
        "wins": wins,
        "rate": round(wins / n, 4) if n else None,
        "ci95": [round(lo, 4), round(hi, 4)] if n else None,  # NaN isn't valid JSON
    }


def team_rows(g: pd.DataFrame) -> pd.DataFrame:
    """Each game twice, once from each side (gold lead and result flipped for red)."""
    blue = pd.DataFrame(
        {"league": g.league, "gold15": g.gold15, "win": g.blue_win, "length": g.game_length_s}
    )
    red = pd.DataFrame(
        {"league": g.league, "gold15": -g.gold15, "win": 1 - g.blue_win, "length": g.game_length_s}
    )
    return pd.concat([blue, red], ignore_index=True)


def gold_lead(g: pd.DataFrame) -> dict[str, Any]:
    """Q1: how much is a 15-minute gold lead worth?"""
    t = team_rows(g)
    edges = [
        -math.inf,
        -5000,
        -4000,
        -3000,
        -2000,
        -1000,
        0,
        1000,
        2000,
        3000,
        4000,
        5000,
        math.inf,
    ]
    t["bucket"] = pd.cut(t.gold15, edges, right=False)
    buckets = []
    for b, grp in t.groupby("bucket", observed=False):
        r = rate(int(grp.win.sum()), len(grp))
        r["from"] = None if math.isinf(b.left) else int(b.left)
        r["to"] = None if math.isinf(b.right) else int(b.right)
        buckets.append(r)
    # One feature, per 1,000 gold, blue's view (the intercept is blue's side edge at even gold).
    X = np.column_stack([np.ones(len(g)), g.gold15 / 1000])
    beta, se, _ = logit_fit(X, g.blue_win.to_numpy(float))
    slope, slope_se = beta[1], se[1]
    side_neutral = {f"+{k}k": round(sigmoid(slope * k), 4) for k in (1, 2, 3, 5)}
    # The lead that makes a coin flip a 70% and a 90% favourite, side-neutral.
    lead_for = {
        f"{int(p * 100)}%": int(round(math.log(p / (1 - p)) / slope * 1000, -1)) for p in (0.7, 0.9)
    }
    return {
        "team_games": len(t),
        "buckets": buckets,
        "per_1000_gold": {
            "log_odds": round(slope, 4),
            "ci95": [round(slope - Z * slope_se, 4), round(slope + Z * slope_se, 4)],
            "odds_ratio": round(math.exp(slope), 3),
        },
        "win_prob_side_neutral": side_neutral,
        "lead_needed_side_neutral": lead_for,
    }


def by_league(g: pd.DataFrame) -> dict[str, Any]:
    """Q2: is a gold lead worth the same everywhere? Per-league slope, then a likelihood-ratio
    test of one shared slope against one per league (each league keeps its own intercept)."""
    counts = g.league.value_counts()
    leagues = sorted(counts[counts >= MIN_LEAGUE_GAMES].index)
    sub = g[g.league.isin(leagues)].reset_index(drop=True)
    y = sub.blue_win.to_numpy(float)
    gold = (sub.gold15 / 1000).to_numpy()
    dummies = pd.get_dummies(sub.league).reindex(columns=leagues).to_numpy(float)
    _, _, ll_shared = logit_fit(np.column_stack([dummies, gold]), y)
    _, _, ll_each = logit_fit(np.column_stack([dummies, dummies * gold[:, None]]), y)
    lr = 2 * (ll_each - ll_shared)
    df = len(leagues) - 1
    rows = []
    for lg in leagues:
        s = sub[sub.league == lg]
        beta, se, _ = logit_fit(
            np.column_stack([np.ones(len(s)), s.gold15 / 1000]), s.blue_win.to_numpy(float)
        )
        lead = s.gold15
        ahead = lead.abs() >= 2000
        leader_won = ((lead > 0) == (s.blue_win == 1))[ahead]
        rows.append(
            {
                "league": lg,
                "games": len(s),
                "log_odds_per_1000": round(beta[1], 4),
                "ci95": [round(beta[1] - Z * se[1], 4), round(beta[1] + Z * se[1], 4)],
                "win_prob_plus_2k": round(sigmoid(2 * beta[1]), 4),
                "leader_2k_plus": rate(int(leader_won.sum()), int(ahead.sum())),
            }
        )
    rows.sort(key=lambda r: r["log_odds_per_1000"], reverse=True)
    return {
        "min_games": MIN_LEAGUE_GAMES,
        "leagues": rows,
        "games": len(sub),
        "same_slope_test": {
            "lr_chi2": round(lr, 2),
            "df": df,
            "p": float(f"{stats.chi2.sf(lr, df):.3g}"),
        },
    }


def side(g: pd.DataFrame, seed: int = 18) -> dict[str, Any]:
    """Q3: where does blue's edge come from: the first 15 minutes, or after? Fit win ~ the four
    15-minute differences; the intercept is blue's edge with the state held level. Two ways to
    turn it into "the share of blue's edge left after 15" (logistic regression isn't
    collapsible, so they differ):
    - averaged: blue's win rate minus the mean prediction with the intercept removed (the games'
      own states kept), over blue's win rate minus 50%;
    - at an even state: sigmoid(intercept) - 50%, over blue's win rate minus 50%.
    Both intervals come from one seeded bootstrap over games."""
    n = len(g)
    gold = g.gold15
    mean = gold.mean()
    sem = gold.std(ddof=1) / math.sqrt(n)
    even = g[gold.abs() < 500]
    X = np.column_stack([np.ones(n), gold / 1000, g.xp15 / 1000, g.cs15 / 10, g.kills15])
    y = g.blue_win.to_numpy(float)
    beta, se, _ = logit_fit(X, y)

    def shares(idx: np.ndarray) -> tuple[float, float]:
        b, _, _ = logit_fit(X[idx], y[idx])
        edge = y[idx].mean() - 0.5
        no_side = (1 / (1 + np.exp(-(X[idx, 1:] @ b[1:])))).mean()
        return float((y[idx].mean() - no_side) / edge), float((sigmoid(b[0]) - 0.5) / edge)

    rng = np.random.default_rng(seed)
    boot = np.array([shares(rng.integers(0, n, n)) for _ in range(BOOTSTRAP)])
    avg_share, even_share = shares(np.arange(n))
    (avg_lo, even_lo), (avg_hi, even_hi) = np.percentile(boot, [2.5, 97.5], axis=0)
    # Homogeneity across leagues of the blue win rate (leagues with enough games).
    counts = g.league.value_counts()
    big = g[g.league.isin(counts[counts >= MIN_LEAGUE_GAMES].index)]
    table = pd.crosstab(big.league, big.blue_win)
    chi2, p, dof, _ = stats.chi2_contingency(table)
    return {
        "blue_win": rate(int(g.blue_win.sum()), n),
        "blue_gold15_mean": round(mean, 1),
        "blue_gold15_ci95": [round(mean - Z * sem, 1), round(mean + Z * sem, 1)],
        "blue_ahead_at_15": rate(int((gold > 0).sum()), n),
        "blue_win_even_gold_within_500": rate(int(even.blue_win.sum()), len(even)),
        "blue_edge_at_equal_state": {
            "intercept_log_odds": round(beta[0], 4),
            "ci95": [round(beta[0] - Z * se[0], 4), round(beta[0] + Z * se[0], 4)],
            "win_prob": round(sigmoid(beta[0]), 4),
            "win_prob_ci95": [
                round(sigmoid(beta[0] - Z * se[0]), 4),
                round(sigmoid(beta[0] + Z * se[0]), 4),
            ],
            "note": "blue win probability with every 15-minute difference at zero",
            "blue_win_rate_without_side_term": round(
                float((1 / (1 + np.exp(-(X[:, 1:] @ beta[1:])))).mean()), 4
            ),
            "share_after_15_averaged": round(avg_share, 3),
            "share_after_15_averaged_ci95": [round(float(avg_lo), 3), round(float(avg_hi), 3)],
            "share_after_15_at_even_state": round(even_share, 3),
            "share_after_15_at_even_state_ci95": [
                round(float(even_lo), 3),
                round(float(even_hi), 3),
            ],
            "bootstrap": BOOTSTRAP,
            "seed": seed,
        },
        "same_rate_across_leagues": {
            "chi2": round(chi2, 2),
            "df": int(dof),
            "p": float(f"{p:.3g}"),
            "leagues": int(table.shape[0]),
        },
    }


def dragon_value(g: pd.DataFrame, seed: int = 18) -> dict[str, Any]:
    """Q4: first dragon and first blood, in gold at 15. win ~ gold + first dragon + first blood;
    each objective's coefficient over gold's, times 1,000. The bootstrap resamples games.
    Games where neither side has first dragon are left out, so 0 means red took it. A second
    fit adds XP, CS and kill differences, to see which effect survives them."""
    known = g.dropna(subset=["blue_first_dragon", "red_first_dragon", "blue_first_blood"])
    nobody = (known.blue_first_dragon == 0) & (known.red_first_dragon == 0)
    d = known[~nobody].reset_index(drop=True)
    X = np.column_stack([np.ones(len(d)), d.gold15 / 1000, d.blue_first_dragon, d.blue_first_blood])
    y = d.blue_win.to_numpy(float)
    beta, se, _ = logit_fit(X, y)
    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(BOOTSTRAP):
        idx = rng.integers(0, len(d), len(d))
        b, _, _ = logit_fit(X[idx], y[idx])
        boots.append([b[2] / b[1] * 1000, b[3] / b[1] * 1000])
    boots_a = np.array(boots)
    out: dict[str, Any] = {
        "games": len(d),
        "games_without_a_first_dragon": int(nobody.sum()),
        "red_first_dragon": rate(int(len(d) - d.blue_first_dragon.sum()), len(d)),
        "bootstrap": BOOTSTRAP,
        "seed": seed,
    }
    for i, name in ((2, "first_dragon"), (3, "first_blood")):
        lo, hi = np.percentile(boots_a[:, i - 2], [2.5, 97.5])
        out[name] = {
            "log_odds": round(beta[i], 4),
            "ci95": [round(beta[i] - Z * se[i], 4), round(beta[i] + Z * se[i], 4)],
            "gold_equivalent": int(round(beta[i] / beta[1] * 1000, -1)),
            "gold_equivalent_ci95": [int(round(lo, -1)), int(round(hi, -1))],
            "blue_share": round(float(X[:, i].mean()), 4),
        }
    full = np.column_stack([X, d.xp15 / 1000, d.cs15 / 10, d.kills15])
    fb, fse, _ = logit_fit(full, y)
    out["with_xp_cs_kills"] = {
        name: {
            "log_odds": round(fb[i], 4),
            "se": round(fse[i], 4),
            "p": float(f"{2 * stats.norm.sf(abs(fb[i] / fse[i])):.3g}"),
        }
        for i, name in ((2, "first_dragon"), (3, "first_blood"))
    }
    # Raw: at even gold (within 500), how often does the first-dragon team win?
    even = d[d.gold15.abs() < 500]
    fd_won = even.blue_first_dragon == even.blue_win
    out["first_dragon_team_wins_at_even_gold"] = rate(int(fd_won.sum()), len(even))
    return out


def comebacks(g: pd.DataFrame) -> dict[str, Any]:
    """Q5: how often does the team 2,000+ gold behind at 15 win, and how much longer is it?"""
    behind = g[g.gold15.abs() >= 2000]
    trailer_won = (behind.gold15 > 0) != (behind.blue_win == 1)
    lengths = behind.game_length_s / 60
    by = []
    for lg, grp in behind.assign(cb=trailer_won).groupby("league"):
        if len(grp) >= MIN_COMEBACK_GAMES:
            r = rate(int(grp.cb.sum()), len(grp))
            r["league"] = lg
            by.append(r)
    by.sort(key=lambda r: r["rate"], reverse=True)
    counts = pd.crosstab(behind.league, trailer_won)
    counts = counts[counts.sum(axis=1) >= MIN_COMEBACK_GAMES]
    chi2, p, dof, _ = stats.chi2_contingency(counts)
    return {
        "threshold_gold": 2000,
        "all": rate(int(trailer_won.sum()), len(behind)),
        "median_minutes_comeback": round(float(lengths[trailer_won].median()), 1),
        "median_minutes_leader_won": round(float(lengths[~trailer_won].median()), 1),
        "min_games": MIN_COMEBACK_GAMES,
        "leagues": by,
        "same_rate_across_leagues": {
            "chi2": round(chi2, 2),
            "df": int(dof),
            "p": float(f"{p:.3g}"),
        },
    }


def elo_before(results: pd.DataFrame, k: float) -> pd.DataFrame:
    """Each game's ratings and prior game counts before it was played, oldest first: start at
    1,500, winner gains k * (1 - expected), no side advantage, one pool for every league."""
    if "game_date" in results:  # chronology is the whole point; don't trust the caller's order
        results = results.sort_values(["game_date", "gameid"], kind="stable")
    rating: dict[Any, float] = {}
    played: dict[Any, int] = {}
    rows = []
    for gid, blue, red, won in results[["gameid", "blue", "red", "blue_win"]].itertuples(
        index=False
    ):
        rb, rr = rating.get(blue, 1500.0), rating.get(red, 1500.0)
        rows.append((gid, rb - rr, min(played.get(blue, 0), played.get(red, 0))))
        delta = k * (won - 1 / (1 + 10 ** (-(rb - rr) / 400)))
        rating[blue], rating[red] = rb + delta, rr - delta
        played[blue], played[red] = played.get(blue, 0) + 1, played.get(red, 0) + 1
    return pd.DataFrame(rows, columns=["gameid", "elo_diff", "min_prior_games"])


def _log_loss(y: np.ndarray, p: np.ndarray) -> float:
    p = np.clip(p, 1e-12, 1 - 1e-12)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def team_strength(
    g: pd.DataFrame,
    results: pd.DataFrame,
    test_patches: list[str],
    k: float = 20,
    min_games: int = 10,
    seed: int = 18,
    bootstrap: int = BOOTSTRAP,
) -> dict[str, Any]:
    """S18b, as pre-registered in docs/prereg-s18b-team-strength.md: does gold's coefficient
    shrink once the Elo difference before the game is in the model?"""
    d = g.merge(elo_before(results, k), on="gameid")
    d = d[d.min_prior_games >= min_games].reset_index(drop=True)
    y = d.blue_win.to_numpy(float)
    one, gold, elo = np.ones(len(d)), (d.gold15 / 1000).to_numpy(), (d.elo_diff / 100).to_numpy()
    xa, xb = np.column_stack([one, gold]), np.column_stack([one, gold, elo])

    def shrink(idx: np.ndarray) -> float:
        ba, _, _ = logit_fit(xa[idx], y[idx])
        bb, _, _ = logit_fit(xb[idx], y[idx])
        return float((ba[1] - bb[1]) / ba[1])

    ba, sa, _ = logit_fit(xa, y)
    bb, sb, _ = logit_fit(xb, y)
    rng = np.random.default_rng(seed)
    boots = [shrink(rng.integers(0, len(d), len(d))) for _ in range(bootstrap)]
    lo, hi = np.percentile(boots, [2.5, 97.5])
    # Held-out: the model's four features with and without Elo, on the model's patch split.
    feats = np.column_stack([one, gold, d.xp15 / 1000, d.cs15 / 10, d.kills15])
    test = d.patch.isin(test_patches).to_numpy()
    held_out = {}
    for name, x in (
        ("four_features", feats),
        ("four_features_plus_elo", np.column_stack([feats, elo])),
    ):
        b, _, _ = logit_fit(x[~test], y[~test])
        held_out[name] = round(_log_loss(y[test], 1 / (1 + np.exp(-(x[test] @ b)))), 4)

    def coef(beta: np.ndarray, se: np.ndarray, i: int) -> dict[str, Any]:
        return {
            "log_odds": round(beta[i], 4),
            "ci95": [round(beta[i] - Z * se[i], 4), round(beta[i] + Z * se[i], 4)],
        }

    return {
        "k": k,
        "min_prior_games": min_games,
        "games": len(d),
        "train_games": int((~test).sum()),
        "test_games": int(test.sum()),
        "gold_per_1000_without_elo": coef(ba, sa, 1),
        "gold_per_1000_with_elo": coef(bb, sb, 1),
        "elo_per_100": coef(bb, sb, 2),
        "gold_shrink": round((ba[1] - bb[1]) / ba[1], 3),
        "gold_shrink_ci95": [round(float(lo), 3), round(float(hi), 3)],
        "corr_elo_gold15": round(float(np.corrcoef(d.elo_diff, d.gold15)[0, 1]), 3),
        "test_log_loss": held_out,
        "bootstrap": bootstrap,
        "seed": seed,
        "post_hoc": _post_hoc(xa, xb, y, gold, elo),
    }


def _post_hoc(
    xa: np.ndarray, xb: np.ndarray, y: np.ndarray, gold: np.ndarray, elo: np.ndarray
) -> dict[str, Any]:
    """Added after the first review, so not pre-registered: a log-odds coefficient grows when
    any other predictor of the result joins the model (logistic regression isn't collapsible),
    so the shrink is also given on the probability scale, and the gold x Elo interaction tests
    whether a lead is worth the same between teams of different strength."""

    def ame(x: np.ndarray) -> float:  # average marginal effect of 1,000 gold on P(win)
        b, _, _ = logit_fit(x, y)
        p = 1 / (1 + np.exp(-(x @ b)))
        return float(np.mean(p * (1 - p)) * b[1])

    def lpm(x: np.ndarray) -> float:  # linear probability model, OLS
        return float(np.linalg.lstsq(x, y, rcond=None)[0][1])

    ame_a, ame_b = ame(xa), ame(xb)
    lpm_a, lpm_b = lpm(xa), lpm(xb)
    bi, si, _ = logit_fit(np.column_stack([xb, gold * elo]), y)
    return {
        "gold_shrink_marginal_effect": round((ame_a - ame_b) / ame_a, 3),
        "gold_shrink_linear_probability": round((lpm_a - lpm_b) / lpm_a, 3),
        "gold_x_elo_per_100": {
            "log_odds": round(bi[3], 4),
            "ci95": [round(bi[3] - Z * si[3], 4), round(bi[3] + Z * si[3], 4)],
        },
    }


def _version(patch: str) -> tuple[int, ...]:
    return tuple(int(x) for x in patch.split("."))


def staleness(games: pd.DataFrame, seed: int = 18, bootstrap: int = BOOTSTRAP) -> dict[str, Any]:
    """S18c, as pre-registered in docs/prereg-s18c-staleness.md: the production logistic
    regression fitted once on the training patches (frozen) against the same pipeline re-fitted
    on every earlier patch before each test patch, scored on that patch."""
    from rift_analytics.model import FEATURES, make_models, time_split

    split = time_split(games)
    x, y = list(FEATURES), "blue_win"
    frozen = make_models()["logistic_regression"].fit(split.train[x], split.train[y])
    rows, losses = [], []
    for patch in split.test_patches:
        here = games[games.patch == patch]
        before = games[games.patch.map(_version) < _version(patch)]
        fresh = make_models()["logistic_regression"].fit(before[x], before[y])
        target = here[y].to_numpy(float)
        # Clipped as model.evaluate does, so a prediction of exactly 0 or 1 can't give inf.
        p_frozen = np.clip(frozen.predict_proba(here[x])[:, 1], 1e-6, 1 - 1e-6)
        p_fresh = np.clip(fresh.predict_proba(here[x])[:, 1], 1e-6, 1 - 1e-6)
        per_game = [
            -(target * np.log(p_frozen) + (1 - target) * np.log(1 - p_frozen)),
            -(target * np.log(p_fresh) + (1 - target) * np.log(1 - p_fresh)),
        ]
        losses.append(per_game[0] - per_game[1])
        rows.append(
            {
                "patch": patch,
                "games": len(here),
                "trained_on_games": len(before),
                "log_loss_frozen": round(float(per_game[0].mean()), 4),
                "log_loss_retrained": round(float(per_game[1].mean()), 4),
                "brier_frozen": round(float(np.mean((p_frozen - target) ** 2)), 4),
                "brier_retrained": round(float(np.mean((p_fresh - target) ** 2)), 4),
            }
        )
    diff = np.concatenate(losses)
    rng = np.random.default_rng(seed)
    boots = [diff[rng.integers(0, len(diff), len(diff))].mean() for _ in range(bootstrap)]
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return {
        "frozen_trained_on": split.train_patches,
        "patches": rows,
        "test_games": len(diff),
        "mean_gain_from_retraining": round(float(diff.mean()), 4),
        "mean_gain_ci95": [round(float(lo), 4), round(float(hi), 4)],
        "bootstrap": bootstrap,
        "seed": seed,
    }


def calibration(model_json: dict[str, Any]) -> dict[str, Any]:
    """The chosen model's held-out calibration (from `train --json`), each bin with the Wilson
    interval of its observed rate; a bin is flagged when its mean prediction is outside it."""
    chosen = model_json["chosen"]
    bins = []
    for b in model_json["models"][chosen]["calibration"]:
        n = b["games"]
        lo, hi = wilson(round(b["observed"] * n), n)
        bins.append(
            {
                **b,
                "observed_ci95": [round(lo, 4), round(hi, 4)],
                "outside": not lo <= b["mean_predicted"] <= hi,
            }
        )
    return {
        "model": chosen,
        "test_games": model_json["test_games"],
        "bins": bins,
        "bins_outside": sum(b["outside"] for b in bins),
    }


def plots(res: dict[str, Any], img: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    img.mkdir(parents=True, exist_ok=True)
    caption = f"Oracle's Elixir 2026, {res['data']['games']:,} complete pro games"

    # Gold lead -> win rate, with the one-feature logistic curve.
    q = res["gold_lead"]
    xs, ys, lo, hi = [], [], [], []
    for b in q["buckets"]:
        mid = (b["from"] if b["from"] is not None else b["to"] - 1000) + 500
        xs.append(mid)
        ys.append(b["rate"])
        lo.append(b["rate"] - b["ci95"][0])
        hi.append(b["ci95"][1] - b["rate"])
    fig, ax = plt.subplots(figsize=(7.5, 4.6))
    grid = np.linspace(-6500, 6500, 200)
    ax.plot(
        grid,
        1 / (1 + np.exp(-q["per_1000_gold"]["log_odds"] * grid / 1000)),
        color="#9aa0a6",
        lw=1.5,
        label="logistic fit, gold only (side-neutral)",
    )
    ax.errorbar(
        xs, ys, yerr=[lo, hi], fmt="o", color="#c8553d", capsize=3, label="observed, 95% CI"
    )
    ax.axhline(0.5, color="#ccc", lw=0.8)
    ax.axvline(0, color="#ccc", lw=0.8)
    ax.set_xlabel("team's gold difference at 15:00 (1,000-gold buckets; outer ones open)")
    ax.set_ylabel("win rate")
    ax.set_title("How much is a 15-minute gold lead worth?")
    ax.legend(loc="upper left", frameon=False)
    ax.text(1, -0.16, caption, transform=ax.transAxes, ha="right", fontsize=8, color="#666")
    fig.tight_layout()
    fig.savefig(img / "s18-gold-lead.png", dpi=150)
    plt.close(fig)

    # Per-league slope.
    rows = res["by_league"]["leagues"]
    fig, ax = plt.subplots(figsize=(7.5, 0.32 * len(rows) + 1.4))
    for i, r in enumerate(reversed(rows)):
        ax.errorbar(
            r["win_prob_plus_2k"],
            i,
            xerr=[
                [r["win_prob_plus_2k"] - sigmoid(2 * r["ci95"][0])],
                [sigmoid(2 * r["ci95"][1]) - r["win_prob_plus_2k"]],
            ],
            fmt="o",
            color="#2f6690",
            capsize=2,
        )
    ax.set_yticks(range(len(rows)), [f"{r['league']} ({r['games']})" for r in reversed(rows)])
    pooled = res["gold_lead"]["win_prob_side_neutral"]["+2k"]
    ax.axvline(pooled, color="#c8553d", lw=1, ls="--", label=f"all games: {pooled:.0%}")
    ax.set_xlabel("modelled win probability of a side-neutral +2,000 gold lead at 15 (95% CI)")
    ax.set_title("Is a 2k lead worth the same in every league?")
    ax.legend(loc="lower right", frameon=False)
    fig.tight_layout()
    fig.savefig(img / "s18-league-lead.png", dpi=150)
    plt.close(fig)

    # Calibration.
    c = res["calibration"]
    fig, ax = plt.subplots(figsize=(5.2, 5.2))
    ax.plot([0, 1], [0, 1], color="#ccc", lw=1, label="perfect")
    pred = [b["mean_predicted"] for b in c["bins"]]
    obs = [b["observed"] for b in c["bins"]]
    err = [
        [o - b["observed_ci95"][0] for o, b in zip(obs, c["bins"], strict=True)],
        [b["observed_ci95"][1] - o for o, b in zip(obs, c["bins"], strict=True)],
    ]
    ax.errorbar(
        pred, obs, yerr=err, fmt="o-", color="#2f6690", capsize=3, label="held-out patches, 95% CI"
    )
    ax.set_xlabel("predicted blue win probability (bin mean)")
    ax.set_ylabel("observed blue win rate")
    ax.set_title(f"Calibration on {c['test_games']:,} held-out games")
    ax.legend(loc="upper left", frameon=False)
    fig.tight_layout()
    fig.savefig(img / "s18-calibration.png", dpi=150)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", type=Path, required=True)
    ap.add_argument("--img", type=Path, default=None, help="write the charts here")
    ap.add_argument("--model-json", type=Path, default=Path("docs/results/model-s18.json"))
    ap.add_argument("--database-url", default=None, help="default: as the CLI")
    args = ap.parse_args()
    engine = create_engine(args.database_url or database_url())
    with engine.connect() as conn:
        g = pd.read_sql_query(text(GAMES), conn)
        results = pd.read_sql_query(text(ALL_RESULTS), conn)
        in_file = conn.execute(text(FILE_COUNTS)).mappings().one()
    for c in ("gold15", "xp15", "cs15", "kills15", "game_length_s"):
        g[c] = g[c].astype(float)
    model_json = json.loads(args.model_json.read_text(encoding="utf-8"))
    res: dict[str, Any] = {
        "data": {
            "games_in_database": in_file["games"],
            "partial": in_file["partial"],
            "complete_without_15_minute_data": in_file["complete_without_15"],
            "games": len(g),
            "first_game": str(g.game_date.min()),
            "last_game": str(g.game_date.max()),
            "leagues": int(g.league.nunique()),
            "games_by_league": {k: int(v) for k, v in g.league.value_counts().items()},
            "patches": sorted(g.patch.dropna().unique().tolist()),
        },
        "gold_lead": gold_lead(g),
        "by_league": by_league(g),
        "side": side(g),
        "dragon_value": dragon_value(g),
        "comebacks": comebacks(g),
        "calibration": calibration(model_json),
    }
    test_patches = model_json["test_patches"]
    from rift_analytics.model import load_games

    res["staleness"] = staleness(load_games(engine))
    res["team_strength"] = {
        "main": team_strength(g, results, test_patches),
        "sensitivity": [
            team_strength(g, results, test_patches, k=k, min_games=m, bootstrap=200)
            for k, m in ((10, 10), (30, 10), (20, 20))
        ],
    }
    args.json.parent.mkdir(parents=True, exist_ok=True)
    # LF on every OS, so a re-run reproduces the committed file byte for byte.
    args.json.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n")
    if args.img:
        plots(res, args.img)
    print(json.dumps({k: res[k] for k in ("data",)}, indent=1))


if __name__ == "__main__":
    main()
