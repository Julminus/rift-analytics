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
