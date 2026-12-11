"""The statistics helpers in scripts/analysis_s18.py, which every ANALYSIS.md number goes through."""

import importlib.util
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sklearn.linear_model import LogisticRegression

_path = Path(__file__).parents[1] / "scripts" / "analysis_s18.py"
_spec = importlib.util.spec_from_file_location("analysis_s18", _path)
assert _spec
assert _spec.loader
a = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(a)


def test_wilson_known_values() -> None:
    # 0 of 10: the textbook upper bound is 0.2775; 5 of 10 is symmetric around 0.5.
    lo, hi = a.wilson(0, 10)
    assert lo == pytest.approx(0, abs=1e-12)
    assert hi == pytest.approx(0.2775, abs=1e-4)
    lo, hi = a.wilson(5, 10)
    assert lo + hi == pytest.approx(1)
    assert all(math.isnan(x) for x in a.wilson(0, 0))


def test_logit_fit_matches_sklearn_and_recovers_the_slope() -> None:
    rng = np.random.default_rng(0)
    x = rng.normal(size=20_000)
    y = (rng.random(20_000) < 1 / (1 + np.exp(-(0.3 + 0.8 * x)))).astype(float)
    beta, se, ll = a.logit_fit(np.column_stack([np.ones_like(x), x]), y)
    ref = LogisticRegression(C=np.inf).fit(x[:, None], y)
    assert beta[0] == pytest.approx(ref.intercept_[0], abs=1e-4)  # lbfgs stops at tol=1e-4
    assert beta[1] == pytest.approx(ref.coef_[0, 0], abs=1e-4)  # lbfgs stops at tol=1e-4
    assert abs(beta[1] - 0.8) < 3 * se[1]  # the true slope is inside a 3-SE band
    assert ll < 0


def test_calibration_flags_bins_outside_their_interval() -> None:
    model = {
        "chosen": "m",
        "test_games": 200,
        "models": {
            "m": {
                "calibration": [
                    {"bin": "0.0-0.5", "games": 100, "mean_predicted": 0.30, "observed": 0.31},
                    {"bin": "0.5-1.0", "games": 100, "mean_predicted": 0.90, "observed": 0.60},
                ]
            }
        },
    }
    out = a.calibration(model)
    assert [b["outside"] for b in out["bins"]] == [False, True]
    assert out["bins_outside"] == 1


def games(n_per_league: int, leagues: tuple[str, ...], seed: int = 0) -> "pd.DataFrame":
    """Blue's view, the winner drawn from a logistic in the gold lead."""
    rng = np.random.default_rng(seed)
    n = n_per_league * len(leagues)
    gold = rng.normal(0, 2500, n).round()
    win = (rng.random(n) < 1 / (1 + np.exp(-gold / 1800))).astype(int)
    fd = rng.integers(0, 2, n)
    return pd.DataFrame(
        {
            "league": np.repeat(leagues, n_per_league),
            "gold15": gold,
            "xp15": gold * 0.8 + rng.normal(0, 500, n),
            "cs15": rng.normal(0, 15, n),
            "kills15": rng.integers(-4, 5, n).astype(float),
            "blue_first_dragon": fd,
            "red_first_dragon": 1 - fd,
            "blue_first_blood": rng.integers(0, 2, n),
            "game_length_s": rng.normal(1900, 300, n),
            "blue_win": win,
        }
    )


def test_team_rows_count_each_game_once_per_side() -> None:
    g = games(50, ("A",))
    t = a.team_rows(g)
    assert len(t) == 100
    assert t.win.sum() == 50  # one winner per game
    assert (t.gold15.iloc[:50].to_numpy() == -t.gold15.iloc[50:].to_numpy()).all()


def test_comebacks_count_the_trailing_team() -> None:
    # Per league, 30 copies of: the leader wins; red comes back from 2.5k down; blue comes
    # back from 2.2k down; a game too close to count.
    base = pd.DataFrame(
        {
            "gold15": [3000.0, 2500.0, -2200.0, -100.0],
            "blue_win": [1, 0, 1, 0],  # leader won, red came back, blue came back, too close
            "game_length_s": [1500.0, 2400.0, 2100.0, 1800.0],
        }
    )
    g = pd.concat(
        [base.assign(league=lg) for lg in ("A", "B") for _ in range(30)], ignore_index=True
    )
    out = a.comebacks(g)
    assert out["all"]["games"] == 180  # the -100 game isn't 2k+ either way
    assert out["all"]["wins"] == 120
    assert out["median_minutes_comeback"] > out["median_minutes_leader_won"]
    assert [lg["league"] for lg in out["leagues"]] == ["A", "B"]


def test_by_league_tests_one_slope_against_one_per_league() -> None:
    out = a.by_league(games(300, ("A", "B", "C")))
    assert out["same_slope_test"]["df"] == 2
    assert {r["league"] for r in out["leagues"]} == {"A", "B", "C"}
    small = a.by_league(games(300, ("A", "B")).iloc[:500])  # B has 200 < 250 games
    assert [r["league"] for r in small["leagues"]] == ["A"]


def test_dragon_value_leaves_out_games_without_a_first_dragon() -> None:
    g = games(400, ("A",))
    g.loc[:9, ["blue_first_dragon", "red_first_dragon"]] = 0
    out = a.dragon_value(g)
    assert out["games_without_a_first_dragon"] == 10
    assert out["games"] == 390
    assert out["red_first_dragon"]["games"] == 390


def test_rate_with_no_games_is_valid_json() -> None:
    import json

    assert json.loads(json.dumps(a.rate(0, 0), allow_nan=False))["ci95"] is None


def _sided(n: int, side_logit: float, gold_per_1k: float, blue_mean_gold: float) -> pd.DataFrame:
    rng = np.random.default_rng(3)
    g = games(n, ("A",), seed=3)
    g["gold15"] = rng.normal(blue_mean_gold, 2500, n).round()
    g["xp15"] = rng.normal(0, 800, n)
    p = 1 / (1 + np.exp(-(side_logit + gold_per_1k * g.gold15 / 1000)))
    g["blue_win"] = (rng.random(n) < p).astype(int)
    return g


def test_side_share_is_near_zero_when_the_edge_is_all_early() -> None:
    # Blue's edge comes only from being ahead at 15 (no side term in the truth).
    edge = a.side(_sided(20_000, 0.0, 0.55, 400))["blue_edge_at_equal_state"]
    assert abs(edge["share_after_15_averaged"]) < 0.25
    assert edge["share_after_15_averaged_ci95"][0] < 0 < edge["share_after_15_averaged_ci95"][1]


def test_side_share_is_near_one_when_the_edge_is_all_late() -> None:
    # Blue is never ahead on average; its whole edge is the side term.
    edge = a.side(_sided(20_000, 0.3, 0.55, 0))["blue_edge_at_equal_state"]
    assert 0.85 < edge["share_after_15_averaged"] < 1.15
    # Non-collapsible: the side term at an even state overstates the marginal edge, which is
    # why ANALYSIS.md leads with the averaged split.
    assert edge["share_after_15_at_even_state"] > edge["share_after_15_averaged"]


def test_dragon_value_signs() -> None:
    g = games(3000, ("A",), seed=5)
    rng = np.random.default_rng(5)
    p = 1 / (1 + np.exp(-(g.gold15 / 1800 + 0.7 * (2 * g.blue_first_dragon - 1))))
    g["blue_win"] = (rng.random(len(g)) < p).astype(int)
    out = a.dragon_value(g)
    assert out["first_dragon"]["gold_equivalent"] > 0
    assert out["with_xp_cs_kills"]["first_dragon"]["log_odds"] > 0
    assert out["red_first_dragon"]["wins"] == len(g) - g.blue_first_dragon.sum()


def test_elo_before_uses_ratings_from_before_each_game() -> None:
    results = pd.DataFrame(
        {"gameid": ["g1", "g2", "g3"], "blue": [1, 1, 3], "red": [2, 2, 1], "blue_win": [1, 1, 0]}
    )
    out = a.elo_before(results, k=20)
    assert out.elo_diff.tolist()[0] == 0  # both start at 1,500
    assert out.elo_diff.tolist()[1] == pytest.approx(20.0)  # 1 won the first: +10 / -10
    # g3: team 3 (new, 1,500) against team 1, who won twice; team 1 is red, so blue - red < 0.
    assert out.elo_diff.tolist()[2] < -10
    assert out.min_prior_games.tolist() == [0, 1, 0]


def test_team_strength_shrinks_gold_when_strength_drives_both() -> None:
    rng = np.random.default_rng(7)
    teams, n = 40, 6000
    strength = rng.normal(0, 1, teams)
    blue, red = rng.integers(0, teams, n), rng.integers(0, teams, n)
    red = np.where(red == blue, (red + 1) % teams, red)
    gap = strength[blue] - strength[red]
    gold = (1500 * gap + rng.normal(0, 2000, n)).round()  # stronger teams get leads
    win = (rng.random(n) < 1 / (1 + np.exp(-(gold / 1800 + gap)))).astype(int)
    g = games(n, ("A",), seed=7).assign(
        gameid=[f"g{i}" for i in range(n)], gold15=gold, blue_win=win, patch="1"
    )
    g.loc[n - 1000 :, "patch"] = "2"
    results = pd.DataFrame({"gameid": g.gameid, "blue": blue, "red": red, "blue_win": win})
    out = a.team_strength(g, results, ["2"], bootstrap=20)
    assert out["gold_shrink"] > 0.1
    # Non-collapsible: on the probability scale the change is larger than on the log-odds one.
    assert out["post_hoc"]["gold_shrink_marginal_effect"] > out["gold_shrink"]
    assert out["elo_per_100"]["log_odds"] > 0
    loss = out["test_log_loss"]
    assert loss["four_features_plus_elo"] < loss["four_features"]


def test_elo_before_sorts_by_date_and_counts_prior_games() -> None:
    results = pd.DataFrame(
        {
            "gameid": ["b", "a", "c"],
            "game_date": pd.to_datetime(["2026-01-02", "2026-01-01", "2026-01-03"]),
            "blue": [1, 1, 1],
            "red": [2, 2, 2],
            "blue_win": [1, 1, 1],
        }
    )
    out = a.elo_before(results, k=20).set_index("gameid")
    assert out.loc["a", "elo_diff"] == 0  # the earliest game, whatever the row order
    assert out.min_prior_games.to_dict() == {"a": 0, "b": 1, "c": 2}


def test_staleness_compares_frozen_and_retrained_per_test_patch() -> None:
    rng = np.random.default_rng(11)
    n = 6000
    patch = np.repeat([f"16.{i:02d}" for i in range(1, 11)], n // 10)
    gold = rng.normal(0, 2500, n)
    games_ = pd.DataFrame(
        {
            "patch": patch,
            "game_date": pd.Timestamp("2026-01-01") + pd.to_timedelta(np.arange(n), unit="h"),
            "gold_diff_15": gold,
            "xp_diff_15": gold * 0.8 + rng.normal(0, 500, n),
            "cs_diff_15": rng.normal(0, 15, n),
            "kill_diff_15": rng.integers(-4, 5, n).astype(float),
            "blue_win": (rng.random(n) < 1 / (1 + np.exp(-gold / 1800))).astype(int),
        }
    )
    out = a.staleness(games_, bootstrap=50)
    rows = out["patches"]
    assert [r["patch"] for r in rows] == ["16.09", "16.10"]  # the newest 20% of the games
    # The first test patch's "every earlier patch" is the frozen model's training set.
    assert rows[0]["log_loss_frozen"] == rows[0]["log_loss_retrained"]
    assert rows[1]["trained_on_games"] == rows[0]["trained_on_games"] + rows[0]["games"]
    assert out["test_games"] == 1200
    assert abs(out["mean_gain_from_retraining"]) < 0.01  # the same relationship in every patch
