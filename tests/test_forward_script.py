"""The S18k forward-test script (scripts/forward_2027.py), on a synthetic stand-in for 2027."""

import contextlib
import importlib.util
import io
import json
import sys
from datetime import date
from pathlib import Path

import joblib
import pandas as pd
import pytest

from rift_analytics import cli, fixture
from rift_analytics.model import FEATURES, games_from_csv, make_models

_scripts = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(_scripts))  # it imports calibration_s18i and analysis_s18
_spec = importlib.util.spec_from_file_location("forward_2027", _scripts / "forward_2027.py")
assert _spec
assert _spec.loader
f = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(f)


def _stand_in(d: Path, games: int = 1_600) -> Path:
    """A synthetic 2026 file with a model trained on its patches, and a synthetic 2027 file
    (another seed, dated 2027, patches 17.xx, its own game ids), under the registered names."""
    d.mkdir(parents=True, exist_ok=True)
    ref = d / f.REF_NAME
    fixture.write_csv(ref, games, seed=1)
    fixture_path = d / "raw-2027.csv"
    fixture.write_csv(fixture_path, games, seed=2)
    new = pd.read_csv(fixture_path, dtype=str, keep_default_na=False)
    new["date"] = new["date"].str.replace("2024-", "2027-", n=1)
    new["year"] = "2027"
    new["patch"] = new["patch"].str.replace("14.", "17.", n=1)
    new["gameid"] = "N" + new["gameid"]
    new.to_csv(d / f.NEW_NAME, index=False)
    fixture_path.unlink()
    g = games_from_csv([ref])
    model = make_models()["logistic_regression"].fit(g[list(FEATURES)], g["blue_win"])
    joblib.dump(model, d / "win15.joblib")
    meta = {"trained_on_patches": sorted(g["patch"].unique())}
    (d / "win15.json").write_text(json.dumps(meta), encoding="utf-8")
    return d


@pytest.fixture(scope="module")
def ran(tmp_path_factory: pytest.TempPathFactory) -> Path:
    d = _stand_in(tmp_path_factory.mktemp("standin"))
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(f, "BOOTSTRAP", 200)
        f.main(["--stand-in", str(d)])
    return d


def test_stand_in_run_writes_every_batch_and_the_readings(ran: Path) -> None:
    out = ran / "out"
    codes = dict(line.split() for line in (out / "exit-codes.txt").read_text().splitlines())
    assert codes["season"] == "0"  # the same generator: nothing drifted
    assert len([n for n in codes if n.startswith("month-")]) == 12
    assert codes["month-2027-12"] == "1"  # no game in December: an error, not judged
    assert {n for n in codes if n.startswith("patch-")} == {
        f"patch-17.{i:02d}" for i in range(1, 11)
    }
    result = json.loads((out / "forward-2027.json").read_text())
    assert result["stand_in"] is True
    assert result["input"]["sha256"] == f.s.sha256(ran / f.NEW_NAME)
    assert result["drift"]["verdict"] == "not shown to break"
    assert result["drift"]["retrain"] is False
    c = result["calibration"]
    assert c["games"] == json.loads((out / "season.json").read_text())["games"]
    # the same generator, the same spread: both slopes near 1, rescale factors near 1
    assert c["slope"]["ci95"][0] < 1 < c["slope"]["ci95"][1]
    assert c["lead_compression"].startswith("not tested")
    assert all(0.8 < v < 1.25 for v in c["described"]["factors_training_sd_over_2027_sd"].values())


def test_season_report_is_what_the_cli_prints(ran: Path) -> None:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cli.main(
            [
                "drift",
                "--rule",
                "v2",
                "--model",
                str(ran / "win15.joblib"),
                "--csv",
                str(ran / f.NEW_NAME),
                str(ran / f.REF_NAME),
                "--since",
                f.SINCE,
                "--until",
                f.UNTIL,
            ]
        )
    assert code == 0
    assert buf.getvalue() == (ran / "out" / "season.json").read_text()


def test_a_changed_2027_file_is_refused_after_the_first_read(ran: Path) -> None:
    new = ran / f.NEW_NAME
    kept = new.read_bytes()
    try:
        new.write_bytes(kept + b"\n")
        with pytest.raises(SystemExit, match="first read recorded"):
            f.main(["--stand-in", str(ran)])
    finally:
        new.write_bytes(kept)


def test_a_game_dated_outside_2027_is_refused(tmp_path: Path) -> None:
    d = _stand_in(tmp_path, games=200)
    new = pd.read_csv(d / f.NEW_NAME, dtype=str, keep_default_na=False)
    new.loc[new["gameid"].eq(new["gameid"].iloc[0]), "date"] = "2026-12-31 20:00:00"
    new.to_csv(d / f.NEW_NAME, index=False)
    with pytest.raises(SystemExit, match="dated outside 2027"):
        f.main(["--stand-in", str(d)])


def test_the_registered_run_refuses_early_and_on_other_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit, match="on or after 2028-01-08"):
        f.main([])
    monkeypatch.setattr(f, "today", lambda: date(2028, 1, 8))
    with pytest.raises(SystemExit, match=r"win15.joblib is missing or not the registered"):
        f.main([])
    f.MODEL.parent.mkdir(parents=True)
    f.MODEL.write_bytes(b"not the model")
    with pytest.raises(SystemExit, match="not the registered file"):
        f.main([])


def test_a_stand_in_cant_read_the_registered_2026_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / f.REF_NAME).write_text("x")
    monkeypatch.setitem(f.SHA256, "2026_csv", f.s.sha256(tmp_path / f.REF_NAME))
    with pytest.raises(SystemExit, match="registered 2026 file"):
        f.main(["--stand-in", str(tmp_path)])


def test_k_matches_s18h() -> None:
    assert [f.k_for(m) for m in (0, 1, 2, 7, 8, 12, 14)] == [2, 2, 2, 2, 3, 3, 3]


def _report(verdict: str, *reasons: str) -> dict[str, object]:
    return {"verdict": verdict, "alert": verdict == "alert", "reasons": list(reasons)}


def test_drift_reading_follows_the_registered_order() -> None:
    ok, a, b = _report("ok"), _report("alert", "A: gold"), _report("alert", "B: excess")
    months = {f"month-2027-{i:02d}": ok for i in range(1, 11)}
    codes = dict.fromkeys(["season", *months], 0)

    def read(season: dict[str, object], **changed: dict[str, object]) -> str:
        reports = {"season": season, **months, **changed}
        c = {**codes, **dict.fromkeys(changed, 3)}
        return str(f.drift_reading(reports, c)["verdict"])

    assert read(_report("alert", "A: x", "C: citl")) == "broke"
    assert read(a) == "the game moved, the model held"
    assert read(ok) == "not shown to break"
    two = {"month-2027-01": b, "month-2027-02": b}
    three = {**two, "month-2027-03": _report("alert", "C: citl")}
    assert read(a, **two) == "the game moved, the model held"  # 10 judged months: k = 3
    assert read(a, **three) == "part of 2027 broke"
    assert read(ok, **dict.fromkeys(months, a)) == "not shown to break"  # A doesn't count
    # a month under 400 games doesn't count, whatever its reasons
    few = {"month-2027-01": _report("too few games", "B: excess"), **months}
    r = f.drift_reading({"season": ok, **few}, {**codes, "month-2027-01": 4})
    assert r["judged_months"] == 9
    assert r["retrain"] is False


def test_lead_reading() -> None:
    # S18i's published 2025 numbers (post hoc there) would read "replicates"
    assert f.lead_reading(1.178, [1.122, 1.226], 0.944, [0.899, 0.982]).endswith("replicates")
    assert f.lead_reading(1.05, [0.98, 1.12], 1.0, [0.95, 1.05]).startswith("not tested")
    assert f.lead_reading(1.2, [1.1, 1.3], 1.15, [1.05, 1.25]) == (
        "lead compression does not replicate"
    )
    assert f.lead_reading(0.8, [0.7, 0.9], 1.3, [1.2, 1.4]) == (
        "lead compression does not replicate"
    )  # the rescale overshoots
    assert f.lead_reading(1.2, [1.1, 1.3], 1.05, [0.84, 1.26]) == "inconclusive"
