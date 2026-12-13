"""The drift check (rift_analytics.drift) and the `drift` command, on synthetic games."""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import roc_auc_score
from sqlalchemy import Engine

from rift_analytics import cli, drift, etl, model
from rift_analytics.fixture import write_csv


def games(n: int, seed: int, patch: str = "16.01", start: str = "2026-01-01") -> pd.DataFrame:
    """Games whose result follows a known logistic model of the four features."""
    rng = np.random.default_rng(seed)
    gold = rng.normal(0, 2_500, n)
    x = {
        "gold_diff_15": gold,
        "xp_diff_15": 0.6 * gold + rng.normal(0, 1_500, n),
        "cs_diff_15": gold / 40 + rng.normal(0, 15, n),
        "kill_diff_15": np.round(gold / 800 + rng.normal(0, 1.5, n)),
    }
    p = 1 / (1 + np.exp(-(0.15 + 0.0006 * gold)))
    return pd.DataFrame(
        {
            "gameid": [f"{patch}-{seed}-{i}" for i in range(n)],
            "game_date": pd.Timestamp(start) + pd.to_timedelta(np.arange(n) % 28, unit="D"),
            "patch": patch,
            **x,
            "blue_win": (rng.random(n) < p).astype(int),
        }
    )


@pytest.fixture(scope="module")
def fitted() -> tuple[object, pd.DataFrame]:
    reference = games(4_000, seed=1)
    lr = model.make_models()["logistic_regression"]
    return lr.fit(reference[list(model.FEATURES)], reference["blue_win"]), reference


def test_psi_is_near_zero_for_the_same_distribution_and_large_for_a_shift() -> None:
    rng = np.random.default_rng(0)
    ref = rng.normal(size=10_000)
    assert drift.psi(ref, rng.normal(size=2_000)) < 0.02
    assert drift.psi(ref, rng.normal(1, 1, 2_000)) > drift.RULES["v1"].psi
    # Discrete values: repeated cut points merge into fewer bins, same data gives exactly 0.
    kills = rng.integers(-3, 4, 5_000).astype(float)
    assert drift.psi(kills, kills) == 0
    assert drift.psi(kills, kills + 2) > drift.RULES["v1"].psi


def test_bootstrap_auc_matches_sklearn_on_each_resample() -> None:
    rng = np.random.default_rng(3)
    y = rng.integers(0, 2, 60).astype(float)
    p = np.round(rng.random(60), 1)  # many ties
    idx = rng.integers(0, 60, (5, 60))
    weights = np.stack([np.bincount(row, minlength=60) for row in idx])
    got = drift._auc(weights, y, p)
    for row, auc in zip(idx, got, strict=True):
        assert auc == pytest.approx(roc_auc_score(y[row], p[row]))


def test_performance_of_a_calibrated_model() -> None:
    rng = np.random.default_rng(4)
    p = rng.uniform(0.05, 0.95, 3_000)
    y = (rng.random(3_000) < p).astype(float)
    perf = drift.performance(y, p, bootstrap=300)
    for value, lo, hi in perf.values():
        assert lo <= value <= hi
    # Calibrated: no excess log loss and no bias, whatever the predictions' spread.
    assert perf["excess_log_loss"][1] < 0 < perf["excess_log_loss"][2]
    assert perf["calibration_in_the_large"][1] < 0 < perf["calibration_in_the_large"][2]
    # Drawn in chunks, the resamples are the ones a single draw makes (250: not a multiple).
    y, p = y[:200], p[:200]
    idx = np.random.default_rng(drift.SEED).integers(0, 200, (250, 200))
    one_shot = (y[idx] - p[idx]).mean(axis=1)
    lo, hi = np.percentile(one_shot, [2.5, 97.5])
    assert drift.performance(y, p, bootstrap=250)["calibration_in_the_large"][1:] == pytest.approx((lo, hi))  # fmt: skip
    one_result = drift.performance(np.ones(50), p[:50], bootstrap=50)
    assert all(np.isnan(v) for v in one_result["roc_auc"])


def test_check_passes_new_games_from_the_same_model(fitted: tuple[object, pd.DataFrame]) -> None:
    lr, reference = fitted
    r = drift.check(lr, reference, games(1_000, seed=2, patch="16.02"))
    assert r["verdict"] == "ok"
    assert not r["alert"]
    assert r["reasons"] == []
    assert r["reference_performance"]["excess_log_loss"] == pytest.approx(0, abs=0.002)
    json.dumps(r)  # plain types only


def test_check_alerts_on_each_rule(fitted: tuple[object, pd.DataFrame]) -> None:
    lr, reference = fitted
    batch = games(1_000, seed=2, patch="16.02")
    gold = drift.check(lr, reference, batch.assign(gold_diff_15=batch["gold_diff_15"] * 3))
    assert gold["alert"]
    assert {r[0] for r in gold["reasons"]} >= {"A", "B"}
    flipped = batch.assign(blue_win=np.where(np.arange(1_000) % 4 == 0, 1 - batch["blue_win"], batch["blue_win"]))  # fmt: skip
    assert [r[0] for r in drift.check(lr, reference, flipped)["reasons"]] == ["B"]
    wins = batch["blue_win"].to_numpy() == 1
    cut = batch.assign(blue_win=np.where(wins & (np.arange(1_000) % 3 == 0), 0, batch["blue_win"]))
    r = drift.check(lr, reference, cut)
    assert "C" in {r[0] for r in r["reasons"]}
    assert r["performance"]["calibration_in_the_large"]["value"] < 0  # observed minus predicted


NEUTRAL = (0.0, -0.01, 0.01)


@pytest.mark.parametrize(
    ("psi", "excess", "citl", "fired"),
    [
        (0.25, NEUTRAL, NEUTRAL, ["A"]),
        (0.2499, NEUTRAL, NEUTRAL, []),
        (0.0, (0.02, 1e-9, 0.05), NEUTRAL, ["B"]),
        (0.0, (0.02, 0.0, 0.05), NEUTRAL, []),  # big enough, but the interval reaches 0
        (0.0, (0.0199, 0.01, 0.03), NEUTRAL, []),  # sure, but too small
        (0.0, NEUTRAL, (0.05, 1e-9, 0.1), ["C"]),
        (0.0, NEUTRAL, (-0.05, -0.1, -1e-9), ["C"]),
        (0.0, NEUTRAL, (0.05, 0.0, 0.1), []),
        (0.0, NEUTRAL, (-0.05, -0.1, 0.0), []),
        (0.0, NEUTRAL, (0.0499, 0.01, 0.09), []),
        (0.3, (0.05, 0.01, 0.09), (0.1, 0.05, 0.15), ["A", "B", "C"]),
    ],
)
def test_the_alert_rule_at_its_boundaries(
    fitted: tuple[object, pd.DataFrame],
    monkeypatch: pytest.MonkeyPatch,
    psi: float,
    excess: tuple[float, float, float],
    citl: tuple[float, float, float],
    fired: list[str],
) -> None:
    lr, reference = fitted
    perf = {"log_loss": NEUTRAL, "brier": NEUTRAL, "roc_auc": NEUTRAL}
    perf |= {"excess_log_loss": excess, "calibration_in_the_large": citl}
    monkeypatch.setattr(drift, "psi", lambda ref, new: psi)
    monkeypatch.setattr(drift, "performance", lambda *args: perf)
    r = drift.check(lr, reference, games(drift.RULES["v1"].min_games, seed=7, patch="16.02"))
    assert sorted({reason[0] for reason in r["reasons"]}) == fired
    assert r["alert"] == bool(fired)
    assert r["verdict"] == ("alert" if fired else "ok")


@pytest.mark.parametrize(("rule", "min_games"), [("v1", 100), ("v2", 400)])
def test_check_needs_min_games_to_alert(fitted: tuple[object, pd.DataFrame], rule: str, min_games: int) -> None:  # fmt: skip
    lr, reference = fitted
    batch = games(min_games, seed=5, patch="16.02")
    batch["gold_diff_15"] *= 3
    small = drift.check(lr, reference, batch.iloc[:-1], rule=rule)
    assert small["reasons"]  # reported...
    assert not small["alert"]  # ...but not alerted on
    assert small["verdict"] == "too few games"
    judged = drift.check(lr, reference, batch, rule=rule)
    assert judged["alert"]
    assert judged["rule"] == rule


def test_v2_keeps_v1s_thresholds_and_needs_400_games() -> None:
    assert drift.RULES["v2"] == drift.RULES["v1"]._replace(min_games=400)


def test_a_rule_judges_on_its_own_alpha(fitted: tuple[object, pd.DataFrame], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    lr, reference = fitted
    at = {0.05: (0.05, 0.01, 0.09), 0.025: (0.05, -0.01, 0.11)}  # B fires only at 95%
    neutral = dict.fromkeys(("log_loss", "brier", "roc_auc", "calibration_in_the_large"), NEUTRAL)
    monkeypatch.setattr(drift, "psi", lambda ref, new: 0.0)

    def perf(y: object, p: object, bootstrap: int = 0, seed: int = 0, alpha: float = 0.05) -> dict[str, object]:  # fmt: skip
        return neutral | {"excess_log_loss": at[alpha]}

    monkeypatch.setattr(drift, "performance", perf)
    monkeypatch.setitem(drift.RULES, "strict", drift.RULES["v1"]._replace(alpha=0.025))
    batch = games(100, seed=7, patch="16.02")
    assert drift.check(lr, reference, batch)["alert"]
    strict = drift.check(lr, reference, batch, rule="strict")
    assert not strict["alert"]
    assert strict["performance"]["excess_log_loss"]["ci95"] == [0.01, 0.09]  # report stays 95%


def test_split_never_puts_a_training_game_in_the_batch() -> None:
    g = pd.concat(games(30, i, f"16.0{i}", f"2026-0{i}-01") for i in (1, 2, 3))
    ref, batch = drift.split(g, ["16.01"])
    assert set(ref["patch"]) == {"16.01"}
    assert set(batch["patch"]) == {"16.02", "16.03"}
    _, batch = drift.split(g, ["16.01"], patches=["16.03"])
    assert set(batch["patch"]) == {"16.03"}
    _, batch = drift.split(g, ["16.01"], since="2026-01-15", until="2026-03-01")
    assert set(batch["patch"]) == {"16.02"}  # 16.01's late games stay out
    no_patch = games(5, 9, "16.04", "2026-01-02").assign(patch=pd.NA)
    ref, batch = drift.split(pd.concat([g, no_patch]), ["16.01"])
    assert len(ref) == 30
    assert len(batch) == 60  # games without a patch can't be placed: in neither
    with pytest.raises(ValueError, match="training patches is loaded"):
        drift.split(g, ["15.24"])
    with pytest.raises(ValueError, match="no game outside"):
        drift.split(g, ["16.01"], patches=["16.01"])


def test_games_from_csv_matches_the_file(tmp_path: Path) -> None:
    path = tmp_path / "games.csv"
    write_csv(path, 60, seed=32)
    raw = pd.read_csv(path)
    teams = raw[(raw["position"] == "team") & (raw["datacompleteness"] == "complete")]
    blue = teams[teams["side"] == "Blue"].set_index("gameid")
    red = teams[teams["side"] == "Red"].set_index("gameid")
    got = model.games_from_csv([path]).set_index("gameid")
    assert set(got.index) == set(blue.index)
    blue, red = blue.loc[got.index], red.loc[got.index]
    assert (got["gold_diff_15"] == blue["golddiffat15"]).all()
    assert (got["kill_diff_15"] == blue["killsat15"] - red["killsat15"]).all()
    assert (got["blue_win"] == blue["result"]).all()
    assert got["game_date"].is_monotonic_increasing
    # A game in two files is read once.
    pd.testing.assert_frame_equal(model.games_from_csv([path, path]), got.reset_index())


def test_games_from_csv_drops_a_game_a_later_file_breaks(tmp_path: Path) -> None:
    path, later = tmp_path / "games.csv", tmp_path / "corrected.csv"
    write_csv(path, 60, seed=32)
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    gone = model.games_from_csv([path])["gameid"].iloc[0]
    red_row = (raw["gameid"] == gone) & (raw["position"] == "team") & (raw["side"] == "Red")
    raw[~red_row].to_csv(later, index=False)  # the game is no longer loadable: its load deletes it
    got = model.games_from_csv([path, later])
    assert gone not in set(got["gameid"])
    assert len(got) == len(model.games_from_csv([path])) - 1
    # A later file that marks a game partial removes it too: its copy replaces the earlier one.
    raw.loc[raw["gameid"] == gone, "datacompleteness"] = "partial"
    raw.to_csv(later, index=False)
    assert gone not in set(model.games_from_csv([path, later])["gameid"])


@pytest.mark.postgres
def test_games_from_csv_equals_load_games(pg: Engine, tmp_path: Path) -> None:
    path = tmp_path / "games.csv"
    write_csv(path, 200, seed=33)
    etl.load(pg, etl.prepare(etl.read_csv(path)))
    # Re-sorted alike: Postgres may order gameids of the same minute by another collation.
    from_db, from_csv = (
        g.sort_values(["game_date", "gameid"]).reset_index(drop=True)
        for g in (model.load_games(pg), model.games_from_csv([path]))
    )
    pd.testing.assert_frame_equal(from_csv, from_db, check_dtype=False)


def _model_on_fixture(tmp_path: Path) -> tuple[Path, Path]:
    csv = tmp_path / "f.csv"
    write_csv(csv, 2_000, seed=14)
    g = model.games_from_csv([csv])
    trained_on = sorted(g["patch"].unique())[:6]
    train = g[g["patch"].isin(trained_on)]
    lr = model.make_models()["logistic_regression"].fit(train[list(model.FEATURES)], train["blue_win"])  # fmt: skip
    path = tmp_path / "m" / "win15.joblib"
    path.parent.mkdir()
    joblib.dump(lr, path)
    path.with_suffix(".json").write_text(json.dumps({"trained_on_patches": trained_on}))
    return path, csv


def test_drift_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    path, csv = _model_on_fixture(tmp_path)
    args = ["drift", "--model", str(path), "--csv", str(csv)]
    assert cli.main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["verdict"] == "ok"
    assert report["games"] > drift.RULES["v2"].min_games
    assert cli.main([*args, "--since", "2024-05-20", "--until", "2024-05-21"]) == 4
    assert json.loads(capsys.readouterr().out)["verdict"] == "too few games"
    assert (
        cli.main([*args, "--patch", "14.10", "--rule", "v2"]) == 4
    )  # 180 games: v1 judges, v2 not
    assert json.loads(capsys.readouterr().out)["rule"] == "v2"
    assert cli.main([*args, "--rule", "v2"]) == 0  # 713 games: enough for v2 too
    assert json.loads(capsys.readouterr().out)["rule"] == "v2"
    monkeypatch.setitem(drift.RULES, "v1", drift.RULES["v1"]._replace(psi=0.0))  # all drift
    assert cli.main([*args, "--patch", "14.10"]) == 3
    assert json.loads(capsys.readouterr().out)["alert"]
    assert cli.main([*args, "--patch", "14.01"]) == 1  # a training patch only
    assert "no game outside" in capsys.readouterr().err


def test_drift_without_a_model_explains(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    assert cli.main(["drift", "--model", str(tmp_path / "none.joblib"), "--csv", "x.csv"]) == 1
    assert "none.json" in capsys.readouterr().err
    path, csv = _model_on_fixture(tmp_path)
    path.with_suffix(".json").write_text("{}")
    assert cli.main(["drift", "--model", str(path), "--csv", str(csv)]) == 1
    assert "lacks trained_on_patches" in capsys.readouterr().err


@pytest.mark.postgres
def test_drift_command_on_the_database(pg: Engine, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    path, csv = _model_on_fixture(tmp_path)
    etl.load(pg, etl.prepare(etl.read_csv(csv)))
    url = pg.url.render_as_string(hide_password=False)
    assert cli.main(["drift", "--model", str(path), "--database-url", url]) == 0
    assert json.loads(capsys.readouterr().out)["verdict"] == "ok"


def test_drift_without_the_extra_explains(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    import sys

    import rift_analytics

    monkeypatch.delattr(rift_analytics, "drift", raising=False)
    monkeypatch.setitem(sys.modules, "rift_analytics.drift", None)
    assert cli.main(["drift"]) == 1
    assert "drift needs the [model] extra" in capsys.readouterr().err


def test_the_measurement_script_breaks_exactly_what_it_says() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "drift_s18f", Path(__file__).parents[1] / "scripts" / "drift_s18f.py"
    )
    assert spec
    assert spec.loader
    s = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(s)
    batch = games(300, seed=6, patch="16.02")
    rng = np.random.default_rng(0)
    flipped = s.flip_results(0.1)(batch, rng)
    assert (flipped["blue_win"] != batch["blue_win"]).sum() == 30
    cut = s.cut_blue_wins(0.2)(batch, rng)
    changed = cut["blue_win"] != batch["blue_win"]
    assert changed.sum() == round(0.2 * batch["blue_win"].sum())
    assert (batch.loc[changed, "blue_win"] == 1).all()  # only wins become losses
    gold = s.scale_gold(1.5)(batch, rng)
    assert (gold["gold_diff_15"] == 1.5 * batch["gold_diff_15"]).all()
    assert gold.drop(columns="gold_diff_15").equals(batch.drop(columns="gold_diff_15"))
    assert s.BREAKS["none"](batch, rng) is batch


def test_the_s18h_selection_is_the_pre_registered_one(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib

    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    s = importlib.import_module("drift_s18h")
    assert len(s.GRID) == 16
    names = list(s.GRID)
    miss = {k: {"false_alarms": 0.06, "power": 0.9} for k in names}  # every rule misses...
    assert s.choose(miss | {names[0]: {"false_alarms": 0.05, "power": 0.5}}) == (names[0], False)
    weak = {"false_alarms": 0.05, "power": 0.5}
    fallback = miss | {names[0]: weak, names[5]: weak | {"power": 0.7}, names[9]: weak}
    assert s.choose(fallback) == (names[5], False)  # the most power, whatever the batch size
    tie = fallback | {names[7]: weak | {"power": 0.7}}
    assert s.choose(tie) == (names[5], False)  # a tie goes to the rule earlier in the grid
    with pytest.raises(SystemExit):
        s.choose(miss)  # ...and nothing keeps false alarms down
    both = {"false_alarms": 0.05, "power": 0.8}
    # The smallest batch wins, even against a better rule on bigger batches.
    pick = miss | {names[3]: both, names[4]: {"false_alarms": 0.0, "power": 1.0}}
    assert s.choose(pick) == (names[3], True)
    # Same batch size: fewer false alarms, then more power, then nearer v1.
    assert s.choose(miss | {names[0]: both, names[1]: both | {"false_alarms": 0.04}}) == (names[1], True)  # fmt: skip
    assert s.choose(miss | {names[0]: both, names[1]: both | {"power": 0.81}}) == (names[1], True)  # fmt: skip
    assert s.choose(miss | {names[0]: both, names[1]: both}) == (names[0], True)


def test_a_smaller_alpha_widens_the_same_resamples_intervals() -> None:
    b = games(300, seed=11)
    y, p = b["blue_win"].to_numpy(float), np.full(300, 0.55)
    p[::2] = 0.4
    wide, narrow = drift.performance(y, p, alpha=0.025), drift.performance(y, p)
    for k, (v, lo, hi) in narrow.items():
        assert wide[k][0] == v
        assert wide[k][1] <= lo <= hi <= wide[k][2]
    assert drift.performance(y, p, alpha=0.05) == narrow
