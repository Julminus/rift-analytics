"""The S18i calibration script (scripts/calibration_s18i.py), on synthetic games."""

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

_scripts = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(_scripts))  # it imports analysis_s18, as when run as a script
_spec = importlib.util.spec_from_file_location("calibration_s18i", _scripts / "calibration_s18i.py")
assert _spec
assert _spec.loader
c = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(c)


def test_slope_recovered_and_elo_takes_the_team_strength() -> None:
    rng = np.random.default_rng(0)
    n = 20_000
    strength = rng.normal(0, 1, n)
    lp = 0.8 * strength + rng.normal(0, 1, n)  # the model's logit, partly driven by strength
    y = (rng.random(n) < 1 / (1 + np.exp(-(lp + strength)))).astype(float)
    a, b, b0, b1, cc = c.fits(y, lp, strength * 100, np.ones(n, bool))
    assert b == pytest.approx(b0)
    assert b > 1.3  # looks under-confident when strength is left out
    assert b1 == pytest.approx(1, abs=0.06)  # with strength in, the true slope is 1
    assert cc == pytest.approx(1, abs=0.08)
    assert a == pytest.approx(0, abs=0.05)


def test_cluster_draw_keeps_clusters_whole() -> None:
    members = [np.array([0, 1, 2]), np.array([3]), np.array([4, 5])]
    for seed in range(20):
        idx = c.cluster_draw(members, np.random.default_rng(seed))
        times = [{int((idx == j).sum()) for j in m} for m in members]
        assert all(len(t) == 1 for t in times)  # each game of a cluster drawn equally often
        assert sum(t.pop() for t in times) == 3  # three clusters drawn


def test_pair_ignores_side() -> None:
    k = c.pair(pd.Series(["x", "y"]), pd.Series(["y", "x"]))
    assert k[0] == k[1]


def test_registered_readings() -> None:
    assert c.q1(1.05, 1.2) == "under-confident"
    assert c.q1(0.8, 0.95) == "over-confident"
    assert c.q1(0.95, 1.2) == "slope not shown to differ from 1"
    assert c.q1_between(0.01, 0.3).startswith("more")
    assert c.q1_between(-0.1, 0.3).startswith("not shown")
    assert c.q2(0.2, [-0.01, 0.4], 0.2, [0.1, 0.3]).startswith("can't")
    assert c.q2(0.2, [0.1, 0.3], 0.15, [0.05, 0.25]) == "the gap persists after team strength"
    assert (
        c.q2(0.2, [0.1, 0.3], 0.05, [-0.05, 0.15]) == "the gap is mostly explained by team strength"
    )
    assert c.q2(0.2, [0.1, 0.3], 0.05, [0.01, 0.15]) == "partly explained, inconclusive"
    assert c.q2(0.2, [0.1, 0.3], 0.15, [-0.01, 0.3]) == "partly explained, inconclusive"


def test_bootstrap_shapes_and_season_frame() -> None:
    rng = np.random.default_rng(2)
    n = 400
    teams = [f"t{i}" for i in range(8)]
    blue = rng.choice(teams, n)
    red = np.array([teams[(teams.index(b) + 1 + rng.integers(0, 7)) % 8] for b in blue])
    results = pd.DataFrame(
        {
            "gameid": [f"g{i}" for i in range(n)],
            "game_date": pd.Timestamp("2025-01-01") + pd.to_timedelta(np.arange(n), unit="h"),
            "blue": blue,
            "red": red,
            "blue_win": rng.integers(0, 2, n),
        }
    )
    p = rng.uniform(0.2, 0.8, n)
    d = c.season_frame(results[["gameid", "blue_win"]], p, results)
    assert d["rated"].sum() > 300
    assert d["cluster"].nunique() <= 28  # 8 teams: at most 28 pairs
    b = c.bootstrap(d, seed=3, n=20)
    assert set(b) == {*c.STATS, "slope_game_level"}
    assert all(len(v) == 20 for v in b.values())


def test_season_results_from_a_file() -> None:
    fixture = Path(__file__).parent / "fixtures" / "oe_sample.csv"
    r = c.season_results(fixture, "2000-01-01", "2100-01-01")
    assert len(r) > 0
    assert (r["blue"] != r["red"]).all()
    assert set(r["blue_win"]) <= {0, 1}
    assert c.season_results(fixture, "2000-01-01", "2000-01-02").empty


def test_each_game_keeps_its_own_cluster_when_elo_reorders() -> None:
    # Same timestamp, listed out of gameid order: elo_before sorts them the other way.
    t = pd.Timestamp("2025-01-01")
    results = pd.DataFrame(
        {
            "gameid": ["g2", "g1", "g3"],
            "game_date": [t, t, t + pd.Timedelta("1h")],
            "blue": ["a", "c", "a"],
            "red": ["b", "d", "c"],
            "blue_win": [1, 0, 1],
        }
    )
    d = c.season_frame(results[["gameid", "blue_win"]], np.full(3, 0.5), results)
    got = dict(zip(d["gameid"], d["cluster"], strict=True))
    assert got == {"g2": "a | b", "g1": "c | d", "g3": "a | c"}
