"""The S18n LEC script (scripts/lec_s18n.py), on synthetic games and the sample CSV."""

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

_scripts = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(_scripts))  # it imports analysis_s18, as when run as a script
_spec = importlib.util.spec_from_file_location("lec_s18n", _scripts / "lec_s18n.py")
assert _spec
assert _spec.loader
lec = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lec)

FIXTURE = Path(__file__).parent / "fixtures" / "oe_sample.csv"


def games(
    slope_lec: float, slope_rest: float, n_lec: int = 1500, n_rest: int = 6000
) -> pd.DataFrame:
    rng = np.random.default_rng(1)
    league = np.array(["LEC"] * n_lec + ["Other"] * n_rest)
    gold = rng.normal(0, 3000, len(league))
    slope = np.where(league == "LEC", slope_lec, slope_rest)
    win = (rng.random(len(league)) < 1 / (1 + np.exp(-slope * gold / 1000))).astype(int)
    cluster = [f"{lg}-{i % 40}" for i, lg in enumerate(league)]  # 40 team pairs per league
    return pd.DataFrame(
        {
            "league": league,
            "gold15": gold,
            "blue_win": win,
            "game_length_s": 1800.0,
            "cluster": cluster,
        }
    )


def test_a_flatter_league_is_found_both_ways() -> None:
    g = games(0.3, 0.6)
    h1, h2 = lec.comeback_test(g, perms=500, draws=200), lec.slope_test(g, perms=300, draws=100)
    assert h1["league_rate"] > h1["others_rate"]
    assert h1["p_predicted"] < 0.01 < 0.99 < h1["p_opposite"]
    assert h2["league_slope"] == pytest.approx(0.3, abs=0.06)
    assert h2["p_predicted"] < 0.01 < 0.99 < h2["p_opposite"]
    assert h1["league_games"] + h1["others_games"] == int((g.gold15.abs() >= 2000).sum())
    assert h1["cluster_ci95"][0] > 0
    assert h2["cluster_ci95"][1] < 0
    lo, hi = h2["cluster_ci95"]
    assert lo < h2["difference"] < hi


def test_a_steeper_league_reads_as_contradicted() -> None:
    res = lec.analyse(games(0.9, 0.6), perms=300, draws=100)
    assert res["contradicted"] == {"h1": True, "h2": True}
    assert res["cluster_interval_agrees"] == {"h1": True, "h2": True}
    assert res["reading"] == "contradicted"


def test_no_difference_is_not_shown() -> None:
    base = games(0.6, 0.6, 1500, 0)
    # the other leagues are four copies of LEC's games: no difference at all
    g = pd.concat([base, *[base.assign(league="Other")] * 4], ignore_index=True)
    res = lec.analyse(g, perms=300, draws=100)
    assert res["reading"] == "not shown"
    assert res["cluster_interval_agrees"] == {"h1": None, "h2": None}
    for h in ("h1_comebacks", "h2_slope"):
        r = res[h]
        assert r["difference"] == pytest.approx(0, abs=1e-4)
        assert r["p_predicted"] + r["p_opposite"] >= 1  # both tails hold the observed value
        assert 0.2 < r["p_predicted"] < 0.8
    # mid-range p-values pinned (seeded): they move with any change to the permutations
    assert res["h1_comebacks"]["p_predicted"] * 301 == pytest.approx(154)
    assert res["h2_slope"]["p_predicted"] * 301 == pytest.approx(144)
    assert res["h2_slope"]["p_opposite"] * 301 == pytest.approx(158)


def test_same_seed_same_p_values() -> None:
    g = games(0.5, 0.6, 300, 1500)
    assert lec.comeback_test(g, perms=200, draws=50) == lec.comeback_test(g, perms=200, draws=50)
    assert lec.slope_test(g, perms=50, draws=20) == lec.slope_test(g, perms=50, draws=20)


def test_cluster_draws_keep_both_groups_and_whole_pairs() -> None:
    g = games(0.6, 0.6, 30, 60)
    seen: list[pd.DataFrame] = []

    def stat(d: pd.DataFrame) -> float:
        seen.append(d)
        return 0.0

    assert lec.cluster_ci(g, stat, seed=1, draws=5) == [0.0, 0.0]
    assert len(seen) == 5
    for d in seen:
        assert (d.league == "LEC").sum() == 30  # LEC's 30 pairs hold one game each
        assert (d.league == "Other").any()
        for pair, n in d.groupby("cluster").size().items():  # each pair drawn whole
            assert n % int((g.cluster == pair).sum()) == 0


def test_holm() -> None:
    assert lec.holm({"h1": 0.01, "h2": 0.04}) == {"h1": True, "h2": True}
    assert lec.holm({"h1": 0.03, "h2": 0.04}) == {"h1": False, "h2": False}
    assert lec.holm({"h1": 0.06, "h2": 0.02}) == {"h1": False, "h2": True}
    assert lec.holm({"h1": 0.025, "h2": 0.05}) == {"h1": True, "h2": True}  # boundaries count


@pytest.mark.parametrize(
    ("supported", "contradicted", "expected"),
    [
        ((True, True), (False, False), "replicates"),
        ((True, False), (False, False), "partly replicates"),
        ((False, True), (False, False), "partly replicates"),
        ((True, False), (False, True), "mixed"),
        ((False, False), (True, False), "contradicted"),
        ((False, False), (True, True), "contradicted"),
        ((False, False), (False, False), "not shown"),
    ],
)
def test_reading(
    supported: tuple[bool, bool], contradicted: tuple[bool, bool], expected: str
) -> None:
    s, c = (
        dict(zip(("h1", "h2"), supported, strict=True)),
        dict(zip(("h1", "h2"), contradicted, strict=True)),
    )
    assert lec.reading(s, c) == expected


def test_rank() -> None:
    rows = [
        {"league": "A", "rate": 0.1},
        {"league": "LEC", "rate": 0.3},
        {"league": "B", "rate": 0.2},
    ]
    assert lec.rank(rows, "rate", "LEC", high_first=True) == {
        "eligible_leagues": 3,
        "rank": 1,
        "chance_of_rank_1": 0.3333,
    }
    assert lec.rank(rows, "rate", "LEC", high_first=False)["rank"] == 3
    assert lec.rank(rows[:1], "rate", "LEC", high_first=True)["rank"] is None  # not eligible


def test_no_lec_is_not_testable() -> None:
    g = games(0.6, 0.6).assign(league="Other")
    assert lec.analyse(g, perms=10, draws=10)["reading"] == "not testable"


def test_season_games_reads_the_csv_as_the_database_rows() -> None:
    g = lec.season_games(FIXTURE, 2024)
    assert len(g) == 21  # games_from_csv's rows; all dated 2024
    assert set(g.league) == {"FXL North", "FXL South", "FXL Cup"}
    assert g.game_length_s.notna().all()
    assert g.cluster.str.contains(" | ").all()  # both teams known
    assert lec.season_games(FIXTURE, 2025).empty  # nothing dated 2025


def test_main_refuses_a_wrong_file_and_a_second_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "2025_LoL_esports_match_data_from_OraclesElixir.csv").write_bytes(FIXTURE.read_bytes())
    monkeypatch.setattr(lec, "RAW", raw)
    out = tmp_path / "out.json"
    monkeypatch.setattr(sys, "argv", ["lec_s18n.py", "--year", "2025", "--json", str(out)])
    with pytest.raises(SystemExit, match="not the registered"):
        lec.main()
    assert not out.exists()
    out.write_text(json.dumps({}), encoding="utf-8")
    with pytest.raises(SystemExit, match="happens once"):
        lec.main()


def test_the_cluster_qualifier_follows_the_side_the_test_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 2025's pattern: both supported, H1's interval above 0, H2's reaching 0
    def fake(p: float, ci: list[float]) -> dict[str, object]:
        return {"p_predicted": p, "p_opposite": 1 - p, "cluster_ci95": ci}

    monkeypatch.setattr(lec, "comeback_test", lambda g, **_: fake(0.0085, [0.014, 0.183]))
    monkeypatch.setattr(lec, "slope_test", lambda g, **_: fake(0.0073, [-0.314, 0.025]))
    res = lec.analyse(games(0.6, 0.6, 300, 1200), perms=10, draws=10)
    assert res["reading"] == "replicates"
    assert res["cluster_interval_agrees"] == {"h1": True, "h2": False}
    # flipped intervals: H1's reaching 0, H2's wholly below it
    monkeypatch.setattr(lec, "comeback_test", lambda g, **_: fake(0.0085, [-0.01, 0.183]))
    monkeypatch.setattr(lec, "slope_test", lambda g, **_: fake(0.0073, [-0.314, -0.01]))
    res = lec.analyse(games(0.6, 0.6, 300, 1200), perms=10, draws=10)
    assert res["cluster_interval_agrees"] == {"h1": False, "h2": True}


def test_registered_seeds_and_formulas_are_pinned() -> None:
    # values from the code that rebuilt lec-2025.json byte for byte (S18o); leads on a
    # 500-gold grid so some sit exactly on the 2,000 threshold. Re-pin only after checking
    # lec-2025.json still rebuilds byte for byte (a numpy bump can change the streams)
    g = games(0.55, 0.6, 400, 1600)
    g = g.assign(gold15=(g.gold15 / 500).round() * 500)
    assert (g.gold15.abs() == 2000).sum() > 0
    res = lec.analyse(g, perms=200, draws=50)
    h1, h2 = res["h1_comebacks"], res["h2_slope"]
    assert (h1["league_games"], h1["league_comebacks"]) == (210, 39)
    assert (h1["others_games"], h1["others_comebacks"]) == (926, 114)
    assert h1["others_rate"] == 0.1231
    assert h1["difference"] == pytest.approx(h1["league_rate"] - h1["others_rate"], abs=1e-4)
    assert h1["difference"] == 0.0626
    assert h1["p_predicted"] == 5 / 201
    assert h1["p_opposite"] == 200 / 201
    assert h1["cluster_ci95"] == [0.0119, 0.0993]
    assert (h2["league_slope"], h2["league_slope_se"]) == (0.4562, 0.0546)
    assert (h2["others_slope"], h2["others_slope_se"]) == (0.591, 0.0304)
    assert h2["difference"] == -0.1348
    assert h2["p_predicted"] == 3 / 201
    assert h2["p_opposite"] == 199 / 201
    assert h2["cluster_ci95"] == [-0.2291, -0.0235]
    assert (h1["seed"], h1["cluster_seed"], h2["seed"], h2["cluster_seed"]) == (18, 20, 19, 21)
    assert (h1["permutations"], h1["cluster_draws"]) == (h2["permutations"], h2["cluster_draws"])
    assert (h1["permutations"], h1["cluster_draws"]) == (200, 50)
    # LEC is the flatter of the two leagues: first on comebacks, first (lowest) on slope
    assert res["descriptive"]["comeback_rank"]["rank"] == 1
    assert res["descriptive"]["slope_rank"]["rank"] == 1


@pytest.mark.parametrize(("p_opp", "contradicted"), [(0.025, True), (0.0251, False)])
def test_contradicted_at_the_registered_0_025(
    monkeypatch: pytest.MonkeyPatch, p_opp: float, contradicted: bool
) -> None:
    fake = {"p_predicted": 1 - p_opp, "p_opposite": p_opp, "cluster_ci95": [-0.2, -0.1]}
    monkeypatch.setattr(lec, "comeback_test", lambda g, **_: fake)
    monkeypatch.setattr(lec, "slope_test", lambda g, **_: {**fake, "cluster_ci95": [0.1, 0.2]})
    res = lec.analyse(games(0.6, 0.6, 300, 1200), perms=10, draws=10)
    assert res["contradicted"] == {"h1": contradicted, "h2": contradicted}
    assert res["reading"] == ("contradicted" if contradicted else "not shown")


@pytest.mark.parametrize(
    ("p_pred", "ci_h1", "ci_h2"),
    [(0.001, [0.0, 0.1], [-0.1, 0.0]), (0.999, [-0.1, 0.0], [0.0, 0.1])],  # supported, contradicted
)
def test_an_interval_ending_at_0_is_not_wholly_on_one_side(
    monkeypatch: pytest.MonkeyPatch, p_pred: float, ci_h1: list[float], ci_h2: list[float]
) -> None:
    fake = {"p_predicted": p_pred, "p_opposite": 1 - p_pred}
    monkeypatch.setattr(lec, "comeback_test", lambda g, **_: {**fake, "cluster_ci95": ci_h1})
    monkeypatch.setattr(lec, "slope_test", lambda g, **_: {**fake, "cluster_ci95": ci_h2})
    res = lec.analyse(games(0.6, 0.6, 300, 1200), perms=10, draws=10)
    assert res["cluster_interval_agrees"] == {"h1": False, "h2": False}


def test_season_games_keeps_one_calendar_year() -> None:
    assert lec.season_games(FIXTURE, 2023).empty  # the 2024 games are not 2023's


def test_season_games_values_are_blues_rows() -> None:
    g = lec.season_games(FIXTURE, 2024).set_index("gameid")
    team = pd.read_csv(FIXTURE, dtype={"gameid": "string"}).query("position == 'team'")
    blue = team[team.side == "Blue"].set_index("gameid").loc[g.index]
    red = team[team.side == "Red"].set_index("gameid").loc[g.index]
    assert (g.gold15 == blue.golddiffat15).all()
    assert (g.blue_win == blue.result).all()
    assert (g.game_length_s == blue.gamelength).all()
    assert list(g.cluster) == [
        " | ".join(sorted(p)) for p in zip(blue.teamid, red.teamid, strict=True)
    ]


def test_each_hypothesis_is_judged_on_its_own_p(monkeypatch: pytest.MonkeyPatch) -> None:
    ci = [0.1, 0.2]
    monkeypatch.setattr(
        lec,
        "comeback_test",
        lambda g, **_: {"p_predicted": 0.001, "p_opposite": 0.999, "cluster_ci95": ci},
    )
    monkeypatch.setattr(
        lec,
        "slope_test",
        lambda g, **_: {"p_predicted": 0.99, "p_opposite": 0.01, "cluster_ci95": ci},
    )
    res = lec.analyse(games(0.6, 0.6, 300, 1200), perms=10, draws=10)
    assert res["supported_holm"] == {"h1": True, "h2": False}
    assert res["contradicted"] == {"h1": False, "h2": True}
    assert res["reading"] == "mixed"


def test_sha256_is_hashlibs(tmp_path: Path) -> None:
    big = tmp_path / "big.bin"
    big.write_bytes(bytes(range(256)) * 9000)  # over 1 MiB: several chunks
    for f in (FIXTURE, big):
        assert lec.sha256(f) == hashlib.sha256(f.read_bytes()).hexdigest()


def test_season_games_refuses_a_game_without_teams(monkeypatch: pytest.MonkeyPatch) -> None:
    real = lec.season_results
    monkeypatch.setattr(lec, "season_results", lambda *a: real(*a).iloc[1:])
    with pytest.raises(ValueError, match="1 games have no teams"):
        lec.season_games(FIXTURE, 2024)


def test_main_writes_one_lf_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "2024_LoL_esports_match_data_from_OraclesElixir.csv").write_bytes(FIXTURE.read_bytes())
    monkeypatch.setattr(lec, "RAW", raw)
    monkeypatch.setattr(lec, "SHA256", {2024: hashlib.sha256(FIXTURE.read_bytes()).hexdigest()})
    out = tmp_path / "res" / "out.json"
    monkeypatch.setattr(sys, "argv", ["lec_s18n.py", "--year", "2024", "--json", str(out)])
    lec.main()
    body = out.read_bytes()
    assert b"\r\n" not in body  # bites on Windows, where the registered run was made
    assert body.endswith(b"}\n")
    res = json.loads(body)
    assert body == (json.dumps(res, indent=1) + "\n").encode()  # the registered layout
    assert list(res) == [
        "input",
        "games",
        "leagues",
        "min_comeback_games",
        "min_league_games",
        "reading",
        "why",
    ]
    assert res["input"]["sha256"] == lec.SHA256[2024]
    assert (res["min_comeback_games"], res["min_league_games"]) == (60, 250)
    assert (res["games"], res["leagues"], res["reading"]) == (21, 3, "not testable")
