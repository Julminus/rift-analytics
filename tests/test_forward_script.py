"""The S18k forward-test script (scripts/forward_2027.py), on a synthetic stand-in for 2027."""

import contextlib
import importlib.util
import io
import json
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any

import joblib
import numpy as np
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


def _stand_in(d: Path, games: int = 2_400) -> Path:
    """A synthetic 2026 file with a model trained on its patches, and a synthetic 2027 file
    (another seed, dated 2027, patches 17.xx, its own game ids), under the registered names."""
    d.mkdir(parents=True, exist_ok=True)
    ref = d / f.REF_NAME
    fixture.write_csv(ref, games, seed=1)
    raw = d / "raw-2027.csv"
    fixture.write_csv(raw, games, seed=2)
    new = pd.read_csv(raw, dtype=str, keep_default_na=False)
    new["date"] = new["date"].str.replace("2024-", "2027-", n=1)
    new["year"] = "2027"
    new["patch"] = new["patch"].str.replace("14.", "17.", n=1)
    new["gameid"] = "N" + new["gameid"]
    new.to_csv(d / f.NEW_NAME, index=False)
    raw.unlink()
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
        with pytest.raises(SystemExit, match="run with --record"):
            f.main(["--stand-in", str(d)])
        f.main(["--stand-in", str(d), "--record"])
        assert not (d / "out" / "season.json").exists()  # --record computes nothing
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
    assert result["input"]["stand_in"] is True
    assert result["input"]["sha256"] == f.s.sha256(ran / f.NEW_NAME)
    assert result["code"] is None
    drift = result["drift"]
    assert drift["judged_months"] >= 3  # months of 400+ games, judged from real reports
    assert drift["k"] == 2
    assert drift["verdict"] == "not shown to break"
    assert drift["retrain"] is False
    c = result["calibration"]
    assert c["games"] == json.loads((out / "season.json").read_text())["games"]
    # the same generator, the same spread: the slope near 1, nothing for the spread to explain
    assert c["slope"]["ci95"][0] < 1 < c["slope"]["ci95"][1]
    assert abs(c["c_eff"] - 1) < f.MIN_SPREAD_CHANGE
    assert c["lead_spread"].startswith("not tested")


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


def test_a_changed_2027_file_is_refused(ran: Path) -> None:
    new = ran / f.NEW_NAME
    kept = new.read_bytes()
    try:
        new.write_bytes(kept + b"\n")
        with pytest.raises(SystemExit, match="is not the file"):
            f.main(["--stand-in", str(ran)])
        with pytest.raises(SystemExit, match="already records sha256"):
            f.main(["--stand-in", str(ran), "--record"])
    finally:
        new.write_bytes(kept)


@pytest.mark.parametrize(("scale", "expected"), [(0.7, "compression"), (1.4, "expansion")])
def test_a_rescaled_season_reads_as_the_spread_predicts(
    ran: Path, monkeypatch: pytest.MonkeyPatch, scale: float, expected: str
) -> None:
    """Leads shrunk or widened after the results were drawn: the slope follows the spread."""
    monkeypatch.setattr(f, "BOOTSTRAP", 200)
    # The stand-in has 45 team pairs, so its intervals are about twice 2025's: a wider margin.
    monkeypatch.setattr(f, "EQUIVALENCE", (0.8, 1.3))
    games = games_from_csv([ran / f.NEW_NAME, ran / f.REF_NAME])
    meta = json.loads((ran / "win15.json").read_text())
    training, batch = f.drift.split(games, meta["trained_on_patches"], since=f.SINCE)
    results = f.s.season_results(ran / f.NEW_NAME, f.SINCE, f.UNTIL)
    model = joblib.load(ran / "win15.joblib")
    before = f.calibration(batch, training, model, results)
    batch[list(FEATURES)] *= scale
    c = f.calibration(batch, training, model, results)
    assert c["c_eff"] == pytest.approx(1 / scale, rel=0.05)
    assert c["slope"]["value"] == pytest.approx(before["slope"]["value"] / scale, rel=0.1)
    assert c["slope_standardised"] == before["slope_standardised"]  # standardising undoes it
    assert c["lead_spread"].startswith("replicates")
    assert expected in c["lead_spread"]
    # the same spread, but results drawn from the model's own probabilities: the slope stays 1
    p = model.predict_proba(batch[list(FEATURES)])[:, 1]
    batch["blue_win"] = (np.random.default_rng(5).random(len(p)) < p).astype(int)
    c = f.calibration(batch, training, model, results)
    assert c["lead_spread"].startswith("does not replicate")


@pytest.mark.parametrize("stray", [1, 4])
def test_games_dated_outside_2027(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stray: int
) -> None:
    monkeypatch.setattr(f, "BOOTSTRAP", 20)
    d = _stand_in(tmp_path, games=300)
    new = pd.read_csv(d / f.NEW_NAME, dtype=str, keep_default_na=False)
    moved = new["gameid"].isin(new["gameid"].unique()[:stray])
    new.loc[moved, "date"] = "2026-12-31 20:00:00"
    new.to_csv(d / f.NEW_NAME, index=False)
    f.main(["--stand-in", str(d), "--record"])
    if stray == 1:  # 0.3% of the games: left out and counted
        f.main(["--stand-in", str(d)])
        result = json.loads((d / "out" / "forward-2027.json").read_text())
        assert result["games_outside_2027_left_out"] == 1
    else:  # 1.3%: another season's file, refused
        with pytest.raises(SystemExit, match=r"4 of [0-9]+ games are outside 2027"):
            f.main(["--stand-in", str(d)])


def test_the_registered_run_refuses_early_and_on_other_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit, match="on or after 2028-01-08"):
        f.main([])
    monkeypatch.setattr(f, "today", lambda: date(2028, 1, 8))
    with pytest.raises(SystemExit, match=r"win15\.joblib is missing or not the registered"):
        f.main([])
    f.MODEL.parent.mkdir(parents=True)
    f.MODEL.write_bytes(b"not the model")
    with pytest.raises(SystemExit, match=r"win15\.joblib is missing or not the registered"):
        f.main([])
    monkeypatch.setitem(f.SHA256, "model", f.s.sha256(f.MODEL))
    with pytest.raises(SystemExit, match=r"win15\.json is missing or not the registered"):
        f.main([])
    f.MODEL.with_suffix(".json").write_text("{}")
    monkeypatch.setitem(f.SHA256, "model_json", f.s.sha256(f.MODEL.with_suffix(".json")))
    with pytest.raises(SystemExit, match=r"2026_LoL.*missing or not the registered"):
        f.main([])
    ref = f.RAW / f.REF_NAME
    ref.parent.mkdir(parents=True)
    ref.write_text("x")
    monkeypatch.setitem(f.SHA256, "2026_csv", f.s.sha256(ref))
    with pytest.raises(SystemExit, match="doesn't exist yet"):
        f.main([])
    (f.RAW / f.NEW_NAME).write_text("y")
    f.main(["--record"])
    with pytest.raises(SystemExit, match="not committed"):  # tmp_path is no git repository
        f.main([])


def test_the_registered_path_with_git_faked(
    ran: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The registered run end to end on the stand-in's files in the registered layout, with
    the sha256s, the date and git faked; one 2027 game dated 2026 is left out, not counted
    as a 2026 game."""
    monkeypatch.chdir(tmp_path)
    f.RAW.mkdir(parents=True)
    f.MODEL.parent.mkdir(parents=True)
    new = pd.read_csv(ran / f.NEW_NAME, dtype=str, keep_default_na=False)
    new.loc[new["gameid"].eq(new["gameid"].iloc[0]), "date"] = "2026-12-31 20:00:00"
    new.to_csv(f.RAW / f.NEW_NAME, index=False)
    ref = pd.read_csv(ran / f.REF_NAME, dtype=str, keep_default_na=False)
    ref["date"] = ref["date"].str.replace("2024-", "2026-", n=1)  # dated as 2026's file
    ref.to_csv(f.RAW / f.REF_NAME, index=False)
    shutil.copy(ran / "win15.joblib", f.MODEL)
    patches = json.loads((ran / "win15.json").read_text())["trained_on_patches"]
    trained = patches[:-2]  # the last two stand-in patches play 2026's held-out games
    f.MODEL.with_suffix(".json").write_text(json.dumps({"trained_on_patches": trained}))
    for key, path in (
        ("model", f.MODEL),
        ("model_json", f.MODEL.with_suffix(".json")),
        ("2026_csv", f.RAW / f.REF_NAME),
    ):
        monkeypatch.setitem(f.SHA256, key, f.s.sha256(path))
    reads = f.drift.split(games_from_csv([f.RAW / f.REF_NAME]), trained)
    monkeypatch.setattr(f, "TRAINING_GAMES", len(reads[0]))
    monkeypatch.setattr(f, "HELD_OUT_2026", len(reads[1]))
    monkeypatch.setattr(f, "MIN_GAMES", 1_000)
    monkeypatch.setattr(f, "BOOTSTRAP", 20)
    monkeypatch.setattr(f, "today", lambda: date(2028, 1, 8))
    calls: list[tuple[str, ...]] = []
    tag = 0
    dirty: set[str] = set()  # paths git reports as not committed as they are

    def fake_git(*args: str) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        code = tag if args[:2] == ("rev-parse", "--verify") else int(args[-1] in dirty)
        out = "".join(f" M {p}\n" for p in dirty) if args[0] == "status" else "abc\n"
        return subprocess.CompletedProcess(args, code, out, "")

    monkeypatch.setattr(f, "git", fake_git)
    f.main(["--record"])
    # amendment 2: a failed run's leftover output, before any forward-2027.json, is refused too
    dirty.add(str(f.OUT / "season.json"))
    with monkeypatch.context() as m:
        m.setattr(f, "calibration", lambda *a, **k: pytest.fail("a statistic was computed"))
        with pytest.raises(SystemExit, match="first complete run"):
            f.main([])
    assert not (f.OUT / "season.json").exists()  # refused before anything is written
    dirty.clear()
    f.main([])
    result = json.loads((f.OUT / "forward-2027.json").read_text())
    assert result["games_outside_2027_left_out"] == 1
    assert result["code"]["tag_commit"] == "abc"
    assert ("ls-files", "--error-unmatch", str(f.OUT / "input.json")) in calls
    # a second run can't replace outputs that aren't committed: the first complete run counts
    for output in ("forward-2027.json", "season.json"):
        dirty.add(str(f.OUT / output))
        with pytest.raises(SystemExit, match="first complete run"):
            f.main([])
        dirty.clear()
    f.main([])  # committed: a re-run is allowed, and git keeps the first
    monkeypatch.setattr(f, "MIN_GAMES", 10**6)
    with pytest.raises(SystemExit, match="complete 2027 games, under 1000000"):
        f.main([])
    # The season-batch floor on its own: the file's 2027 games reach the floor, the batch
    # (here one game short, as if a game carried a training patch) does not.
    split = f.drift.split
    games = games_from_csv([f.RAW / f.NEW_NAME, f.RAW / f.REF_NAME])
    n = len(split(games, trained, since=f.SINCE, until=f.UNTIL)[1])
    monkeypatch.setattr(f, "MIN_GAMES", n)
    f.main([])  # exactly at both floors: runs

    def one_short(*args: Any, **kw: Any) -> tuple[pd.DataFrame, pd.DataFrame]:
        reference, batch = split(*args, **kw)
        return (reference, batch.iloc[1:]) if "since" in kw else (reference, batch)

    monkeypatch.setattr(f.drift, "split", one_short)
    with pytest.raises(SystemExit, match=f"{n - 1} games in the 2027 batch, under {n}"):
        f.main([])
    monkeypatch.setattr(f.drift, "split", split)
    monkeypatch.setattr(f, "MIN_GAMES", 1_000)
    monkeypatch.setattr(f, "TRAINING_GAMES", len(reads[0]) + 1)
    with pytest.raises(SystemExit, match="2026 reads as"):
        f.main([])
    tag = 1
    with pytest.raises(SystemExit, match="no git tag"):
        f.main([])


def test_a_stand_in_cant_read_the_registered_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / f.REF_NAME).write_text("x")
    (tmp_path / "win15.joblib").write_text("m")
    monkeypatch.setitem(f.SHA256, "model", f.s.sha256(tmp_path / "win15.joblib"))
    with pytest.raises(SystemExit, match="registered model or files"):
        f.main(["--stand-in", str(tmp_path)])
    monkeypatch.setitem(f.SHA256, "2026_csv", f.s.sha256(tmp_path / f.REF_NAME))
    monkeypatch.setitem(f.SHA256, "model", "other")
    with pytest.raises(SystemExit, match="registered model or files"):
        f.main(["--stand-in", str(tmp_path)])


def test_committed_and_clean_ask_real_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The checks the registered run relies on, against git itself rather than a fake."""
    monkeypatch.chdir(tmp_path)

    def git(*args: str) -> None:
        subprocess.run(["git", *args], check=True, capture_output=True)

    def commit() -> None:
        identity = ("-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false")
        git(*identity, "commit", "-qm", "x")

    git("init", "-q")
    Path("other").write_text("x\n")
    git("add", "other")
    commit()  # a HEAD exists, so only ls-files can tell an untracked file apart
    out = Path("out")
    path = out / "input.json"
    out.mkdir()
    path.write_text("{}\n")
    assert not f.committed(path)  # untracked
    assert not f.clean(out)
    git("add", str(path))
    assert not f.committed(path)  # staged only
    assert not f.clean(out)
    commit()
    assert f.committed(path)
    assert f.clean(out)
    (out / "season.json").write_text("{}\n")
    assert f.committed(path)
    assert not f.clean(out)  # another output, untracked
    (out / "season.json").unlink()
    Path("other").write_text("changed\n")
    assert f.clean(out)  # a change outside the folder doesn't count
    Path(".git/info").mkdir(exist_ok=True)
    Path(".git/info/exclude").write_text("*.json\n")
    (out / "season.json").write_text("{}\n")
    assert not f.clean(out)  # ignored, still not committed (amendment 3)
    (out / "season.json").unlink()
    path.write_text("{ }\n")
    assert not f.committed(path)  # changed since
    assert not f.clean(out)
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "no-repo"))
    path.write_text("{}\n")
    assert not f.clean(out)  # git fails: not clean


@pytest.mark.parametrize("name", ["x/../../escaped", "x\\..\\..\\escaped"])
def test_a_patch_name_cant_write_outside_the_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    d = _stand_in(tmp_path / "s", games=600)
    new = pd.read_csv(d / f.NEW_NAME, dtype=str, keep_default_na=False)
    new.loc[new["patch"].eq("17.10"), "patch"] = name
    new.to_csv(d / f.NEW_NAME, index=False)
    f.main(["--stand-in", str(d), "--record"])
    monkeypatch.setattr(f, "calibration", lambda *a, **k: pytest.fail("a statistic was computed"))
    with pytest.raises(SystemExit, match="plain file names"):
        f.main(["--stand-in", str(d)])
    assert sorted(p.name for p in (d / "out").iterdir()) == ["input.json"]
    assert not list(tmp_path.rglob("escaped*"))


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
    few = {**months, "month-2027-01": _report("too few games", "B: excess")}
    r = f.drift_reading({"season": ok, **few}, {**codes, "month-2027-01": 4})
    assert r["judged_months"] == 9
    assert r["retrain"] is False


def test_lead_reading() -> None:
    # S18i's published 2025 numbers (post hoc there; c_eff = 1.818 / 1.426) read "replicates"
    assert f.lead_reading(1.275, [1.122, 1.226], [0.899, 0.982]) == (
        "replicates: narrower leads, slope above 1 (lead compression)"
    )
    assert f.lead_reading(0.7, [0.62, 0.72], [0.9, 1.05]) == (
        "replicates: wider leads, slope below 1 (lead expansion)"
    )
    assert f.lead_reading(1.03, [0.95, 1.1], [0.93, 1.07]).startswith("not tested")
    assert f.lead_reading(1.03, [1.1, 1.3], [1.05, 1.25]) == (
        "does not replicate: the slope departed from 1 without the spread moving"
    )
    assert f.lead_reading(1.25, [0.95, 1.08], [0.8, 0.9]).startswith("does not replicate")
    assert f.lead_reading(1.25, [0.8, 0.9], [0.7, 0.8]).startswith("does not replicate")
    assert f.lead_reading(1.25, [1.05, 1.15], [0.84, 0.95]).startswith("partly")
