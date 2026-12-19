"""S18k: the 2027 forward test, registered in docs/prereg-s18k-2027.md before any 2027 game
existed. Two commands, with a commit and push between them, run it on the registered files:

    uv run --locked python scripts/forward_2027.py --record   # hash the 2027 file, nothing else
    git add docs/results/forward-2027/input.json && git commit ... && git push
    uv run --locked python scripts/forward_2027.py            # the analysis

The analysis writes:
1. the v2 drift run of S18h on 2027 (the season, each month, each patch), one JSON report per
   batch as `rift-analytics drift --rule v2` prints it, and each batch's exit code;
2. the calibration slope of the 2026 model on 2027, with the features as they come and
   standardised within 2027, with team-pair cluster bootstrap intervals as S18i;
3. the registered readings of both, the code's commit and library versions, in
   forward-2027.json.

It refuses to run before 2028-01-08, on any model or 2026 file but the registered ones
(sha256), on a 2026 file that no longer reads as 7,474 + 2,312 games, without the git tag
prereg-s18k-final, on a 2027 file other than the one recorded in a committed input.json, on a file
with more than 1% of its games dated outside 2027, on a 2027 batch under 5,000 games, on a
2027 patch name that isn't a plain file name (amendment 3), or while anything in its output
folder, ignored files included, isn't committed (amendments 1 to 3).
`--stand-in DIR` runs the same code on DIR's synthetic files (for the tests): it skips the
date, sha256, git and size checks, refuses the registered model and 2026 file, and writes to
DIR/out.

League-blind: team ids are used only for the bootstrap clusters; nothing is per league or team.
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import re
import subprocess
import sys
from datetime import UTC, date, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

import calibration_s18i as s  # scripts/ is on sys.path when run as a script
import joblib
import numpy as np
import pandas as pd
from analysis_s18 import logit_fit

from rift_analytics import drift
from rift_analytics.model import FEATURES, games_from_csv

NEW_NAME = "2027_LoL_esports_match_data_from_OraclesElixir.csv"
REF_NAME = "2026_LoL_esports_match_data_from_OraclesElixir.csv"
RAW = Path("data/raw")
MODEL = Path("models/oe2026/win15.joblib")
OUT = Path("docs/results/forward-2027")
SHA256 = {
    "model": "c599b9d7e6126a126f9b025f6c78529510c98e1054ceadfcd32fcb20dd736446",
    "model_json": "16097d90676c184956483586bf4d38b0ed21bee5bbf254be2e98694a2eb2368b",
    "2026_csv": "37833c6e53d612220c52b48a7ef27ad92e8cc11bf74478850cd7daad4d5d2d3a",
}
TAG = "prereg-s18k-final"  # the registered code; any later change to CODE is listed in the result
CODE = [
    "scripts/forward_2027.py",
    "scripts/calibration_s18i.py",
    "scripts/analysis_s18.py",
    "src/rift_analytics",
    "uv.lock",
]
SINCE, UNTIL = "2027-01-01", "2028-01-01"
RUN_FROM = date(2028, 1, 8)
SEED = 27
BOOTSTRAP = 1_000
EQUIVALENCE = (0.85, 1.15)  # the standardised slope's interval must sit inside this
MIN_SPREAD_CHANGE = 0.05  # c_eff within this of 1: the spread didn't move, nothing to test
MAX_OUTSIDE = 0.01  # more of the file's games dated outside 2027 than this: refused
MIN_GAMES = 5_000  # a smaller 2027 season batch: refused (2025's had 9,224 games)
TRAINING_GAMES, HELD_OUT_2026 = 7_474, 2_312  # the 2026 file must still read as in S18f-S18i


def today() -> date:
    return datetime.now(UTC).date()


def git(*args: str) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True, check=False)
    except FileNotFoundError:
        raise SystemExit("refused: the registered run needs git") from None


def committed(path: Path) -> bool:
    """git tracks `path` and it is as committed at HEAD."""
    return not (
        git("ls-files", "--error-unmatch", str(path)).returncode
        or git("diff", "--quiet", "HEAD", "--", str(path)).returncode
    )


def clean(folder: Path) -> bool:
    """Nothing under `folder` is changed, staged, untracked or ignored (amendments 1 to 3)."""
    status = git("status", "--porcelain", "--untracked-files=all", "--ignored", "--", str(folder))
    return not (status.returncode or status.stdout.strip())


def k_for(m: int) -> int:
    """The smallest number of alerting months with a chance under 5% if each of m judged
    months alerted independently 5% of the time (S18h: 2 for m <= 7, 3 for m from 8 to 14)."""
    k = 1
    while (
        k <= m and sum(math.comb(m, j) * 0.05**j * 0.95 ** (m - j) for j in range(k, m + 1)) >= 0.05
    ):
        k += 1
    return max(k, 2)


def through_b_or_c(report: dict[str, Any]) -> bool:
    return bool(report["alert"]) and any(r[0] in "BC" for r in report["reasons"])


def drift_reading(reports: dict[str, dict[str, Any]], codes: dict[str, int]) -> dict[str, Any]:
    """S18h part 3's decision rule, on 2027: season B/C = broke; else k months B/C = part of
    2027 broke; else season A alone = the game moved, the model held; else not shown to break."""
    judged = [
        n
        for n in codes
        if n.startswith("month-")
        and codes[n] in (0, 3)
        and reports[n]["verdict"] != "too few games"
    ]
    k = k_for(len(judged))
    months_bc = [n for n in judged if through_b_or_c(reports[n])]
    season = reports.get("season")
    if season is not None and through_b_or_c(season):
        verdict = "broke"
    elif len(months_bc) >= k:
        verdict = "part of 2027 broke"
    elif season is not None and season["alert"]:
        verdict = "the game moved, the model held"
    else:
        verdict = "not shown to break"
    return {
        "verdict": verdict,
        "season_verdict": None if season is None else season["verdict"],
        "season_reasons": None if season is None else season["reasons"],
        "judged_months": len(judged),
        "k": k,
        "months_alerting_through_b_or_c": months_bc,
        "retrain": verdict in ("broke", "part of 2027 broke"),
    }


def lead_reading(c_eff: float, ci_raw: list[float], ci_std: list[float]) -> str:
    """The registered reading of the lead-spread question. c_eff is the SD of the model's
    logit on the training games over its SD on 2027 (no result used): the slope the spread
    alone predicts. Above 1, 2027's leads are narrower."""
    if abs(c_eff - 1) < MIN_SPREAD_CHANGE:
        if ci_raw[0] > 1 or ci_raw[1] < 1:
            return "does not replicate: the slope departed from 1 without the spread moving"
        return "not tested: 2027's spread of predictions is within 5% of the training games'"
    if not (ci_raw[0] > 1 if c_eff > 1 else ci_raw[1] < 1):
        return "does not replicate: the spread moved and the slope did not follow it"
    if EQUIVALENCE[0] <= ci_std[0] and ci_std[1] <= EQUIVALENCE[1]:
        if c_eff > 1:
            return "replicates: narrower leads, slope above 1 (lead compression)"
        return "replicates: wider leads, slope below 1 (lead expansion)"
    return "partly: the slope followed the spread, but not by the amount the spread predicts"


def record_input(path: Path, out: Path, stand_in: bool) -> dict[str, Any]:
    """`--record`: the 2027 file's sha256, size and modification time, to out/input.json.
    Refused if input.json already holds another file's sha256."""
    record = {
        "stand_in": stand_in,
        "file": path.name,
        "sha256": s.sha256(path),
        "bytes": path.stat().st_size,
        "modified_utc": datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(),
        "recorded_utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    first = out / "input.json"
    if first.exists():
        kept: dict[str, Any] = json.loads(first.read_text(encoding="utf-8"))
        if kept["sha256"] != record["sha256"]:
            raise SystemExit(f"refused: {first} already records sha256 {kept['sha256']}")
        return kept
    out.mkdir(parents=True, exist_ok=True)
    first.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record


def recorded_input(path: Path, out: Path, stand_in: bool) -> dict[str, Any]:
    """The analysis reads only the file input.json records, and (registered run) only once
    input.json is committed unchanged."""
    first = out / "input.json"
    if not first.exists():
        raise SystemExit(f"refused: no {first}; run with --record, commit and push it first")
    if not stand_in and not committed(first):
        raise SystemExit(f"refused: {first} is not committed as it is; commit and push it first")
    kept: dict[str, Any] = json.loads(first.read_text(encoding="utf-8"))
    if s.sha256(path) != kept["sha256"]:
        raise SystemExit(f"refused: {path} is not the file {first} records")
    return kept


def code_record() -> dict[str, Any]:
    """The commit the analysis runs at, the files of CODE changed since the registration tag,
    and the library versions."""
    if git("rev-parse", "--verify", "--quiet", f"refs/tags/{TAG}").returncode:
        raise SystemExit(f"refused: no git tag {TAG}; fetch it (git fetch --tags)")
    changed = git("diff", "--name-only", TAG, "--", *CODE).stdout.split()
    changed += git("ls-files", "--others", "--exclude-standard", "--", *CODE).stdout.split()
    return {
        "tag_commit": git("rev-parse", f"{TAG}^{{commit}}").stdout.strip(),
        "commit": git("rev-parse", "HEAD").stdout.strip(),
        "changed_since_registration": changed,
        "versions": {p: version(p) for p in ("numpy", "pandas", "scikit-learn", "joblib")},
    }


def run_drift(
    games: pd.DataFrame, trained_on: list[str], model: Any, new_patches: list[str], out: Path
) -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
    """S18h's batches on 2027, through the same calls as `rift-analytics drift --rule v2`; each
    report as the CLI prints it, and its exit code (0 ok, 3 alert, 4 too few, 1 error)."""
    starts = pd.date_range(SINCE, UNTIL, freq="MS")
    batches: dict[str, dict[str, Any]] = {"season": {"since": SINCE, "until": UNTIL}}
    for a, b in itertools.pairwise(starts):
        batches[f"month-{a:%Y-%m}"] = {"since": f"{a:%Y-%m-%d}", "until": f"{b:%Y-%m-%d}"}
    for p in new_patches:
        batches[f"patch-{p}"] = {"patches": [p], "since": SINCE, "until": UNTIL}
    reports: dict[str, dict[str, Any]] = {}
    codes: dict[str, int] = {}
    for name, kw in batches.items():
        try:
            reference, batch = drift.split(games, trained_on, **kw)
            found = drift.check(model, reference, batch, rule="v2")
        except ValueError as exc:  # the CLI prints this to stderr and exits 1
            (out / f"{name}.json").write_text("", encoding="utf-8")
            codes[name] = 1
            print(f"{name}: error: {exc}", file=sys.stderr)
            continue
        (out / f"{name}.json").write_text(json.dumps(found, indent=2) + "\n", encoding="utf-8")
        reports[name] = found
        codes[name] = 3 if found["alert"] else 4 if found["verdict"] == "too few games" else 0
    (out / "exit-codes.txt").write_text(
        "".join(f"{n} {c}\n" for n, c in codes.items()), encoding="utf-8"
    )
    return reports, codes


def calibration(
    batch: pd.DataFrame, training: pd.DataFrame, model: Any, results: pd.DataFrame
) -> dict[str, Any]:
    """logit P(blue wins) = a + b logit(p) on 2027's games, with p from the features as they
    come and from the features standardised within 2027 (each multiplied by its training SD
    over its 2027 SD; no result used). Team-pair cluster bootstrap: both fits on each draw,
    the 2027 SDs re-estimated on each draw."""
    x = list(FEATURES)
    train_sd = training[x].std().to_numpy(float)
    p = model.predict_proba(batch[x])[:, 1]
    d = s.season_frame(batch, p, results).merge(batch[["gameid", *x]], on="gameid", validate="1:1")
    y = d["blue_win"].to_numpy(float)
    lp, feats = d["lp"].to_numpy(float), d[x].to_numpy(float)

    def fit(i: np.ndarray) -> list[float]:
        f = feats[i]
        scaled = pd.DataFrame(f * (train_sd / f.std(axis=0, ddof=1)), columns=x)
        q = np.clip(model.predict_proba(scaled)[:, 1], 1e-6, 1 - 1e-6)
        one = np.ones(len(i))
        (a, b), _, _ = logit_fit(np.column_stack([one, lp[i]]), y[i])
        (a2, b2), _, _ = logit_fit(np.column_stack([one, np.log(q / (1 - q))]), y[i])
        return [float(a), float(b), float(a2), float(b2)]

    names = ["intercept", "slope", "intercept_standardised", "slope_standardised"]
    point = dict(zip(names, fit(np.arange(len(y))), strict=True))
    codes = pd.factorize(d["cluster"])[0]
    order = np.argsort(codes, kind="stable")
    members = np.split(order, np.flatnonzero(np.diff(codes[order])) + 1)
    rng = np.random.default_rng(SEED)
    boots = np.array([fit(s.cluster_draw(members, rng)) for _ in range(BOOTSTRAP)]).T
    stats = {
        k: {"value": round(v, 4), "ci95": s.ci(b)}
        for (k, v), b in zip(point.items(), boots, strict=True)
    }

    def sd_logit(f: pd.DataFrame) -> float:
        r = np.clip(model.predict_proba(f[x])[:, 1], 1e-6, 1 - 1e-6)
        return float(np.std(np.log(r / (1 - r)), ddof=1))

    c_eff = sd_logit(training) / sd_logit(batch)
    return {
        "games": len(d),
        "clusters": int(d["cluster"].nunique()),
        **stats,
        "c_eff": round(c_eff, 4),
        "reading_as_they_come": s.q1(*stats["slope"]["ci95"]),
        "reading_standardised": s.q1(*stats["slope_standardised"]["ci95"]),
        "lead_spread": lead_reading(
            c_eff, stats["slope"]["ci95"], stats["slope_standardised"]["ci95"]
        ),
        "described": {
            "factors_training_sd_over_2027_sd": {
                k: round(float(v), 4) for k, v in (training[x].std() / batch[x].std()).items()
            },
            "sd_2027": {k: round(float(batch[k].std()), 2) for k in x},
            "sd_training": {k: round(float(training[k].std()), 2) for k in x},
            "sd_logit_p_2027": round(sd_logit(batch), 4),
            "sd_logit_p_training": round(sd_logit(training), 4),
        },
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--record", action="store_true", help="record the 2027 file's sha256, stop")
    ap.add_argument("--stand-in", type=Path, help="run on this folder's synthetic files")
    args = ap.parse_args(argv)
    stand_in = args.stand_in is not None
    if not stand_in:
        new, ref, model_path, out = RAW / NEW_NAME, RAW / REF_NAME, MODEL, OUT
        if today() < RUN_FROM:
            raise SystemExit(f"refused: the registered run is on or after {RUN_FROM}")
        for key, path in (
            ("model", model_path),
            ("model_json", model_path.with_suffix(".json")),
            ("2026_csv", ref),
        ):
            if not path.exists() or s.sha256(path) != SHA256[key]:
                raise SystemExit(f"refused: {path} is missing or not the registered file")
    else:
        d = args.stand_in
        new, ref, model_path, out = d / NEW_NAME, d / REF_NAME, d / "win15.joblib", d / "out"
        if s.sha256(ref) == SHA256["2026_csv"] or s.sha256(model_path) == SHA256["model"]:
            raise SystemExit("refused: a stand-in run can't read the registered model or files")
    if not new.exists():
        raise SystemExit(f"refused: {new} doesn't exist yet")
    if args.record:
        print(json.dumps(record_input(new, out, stand_in), indent=2))
        return
    record = recorded_input(new, out, stand_in)
    if not stand_in and not clean(out):  # amendments 1 to 3
        raise SystemExit(
            f"refused: {out} holds changes that aren't committed; the first complete run is"
            " the registered result, so commit every output of a run (a failed run's too)"
            " before running again"
        )
    code = None if stand_in else code_record()

    alone = games_from_csv([new])
    inside = alone["game_date"].ge(SINCE) & alone["game_date"].lt(UNTIL)
    if (~inside).sum() > MAX_OUTSIDE * len(alone):  # another season's file, not stray games
        raise SystemExit(f"refused: {(~inside).sum()} of {len(alone)} games are outside 2027")
    patches = sorted(alone.loc[inside, "patch"].dropna().unique())
    # amendment 3: each patch names a file in `out`; "x/../../y" would write outside it
    if odd := [p for p in patches if not re.fullmatch(r"[0-9A-Za-z._ -]+", p)]:
        raise SystemExit(f"refused: patch names that aren't plain file names: {odd}")
    meta = json.loads(model_path.with_suffix(".json").read_text(encoding="utf-8"))
    trained_on = meta["trained_on_patches"]
    model = joblib.load(model_path)
    games = games_from_csv([new, ref])  # as S18h: the new file, then the training season's
    if not stand_in and inside.sum() < MIN_GAMES:  # before split, which fails on no game
        raise SystemExit(f"refused: {inside.sum()} complete 2027 games, under {MIN_GAMES}")
    training, batch = drift.split(games, trained_on, since=SINCE, until=UNTIL)
    if not stand_in:
        # From the 2026 file alone: a stray 2027-file game dated 2026 mustn't count here.
        reads = drift.split(games_from_csv([ref]), trained_on)
        if tuple(map(len, reads)) != (TRAINING_GAMES, HELD_OUT_2026):
            raise SystemExit(f"refused: 2026 reads as {len(reads[0])} + {len(reads[1])} games")
        if len(batch) < MIN_GAMES:
            raise SystemExit(f"refused: {len(batch)} games in the 2027 batch, under {MIN_GAMES}")
    # Calibration first, in memory: a failure here (say, games without teams) shows nothing.
    cal = calibration(batch, training, model, s.season_results(new, SINCE, UNTIL))
    reports, codes = run_drift(games, trained_on, model, patches, out)
    result = {
        "prereg": "docs/prereg-s18k-2027.md",
        "stand_in": stand_in,
        "input": record,
        "sha256": {
            "model": s.sha256(model_path),
            "model_json": s.sha256(model_path.with_suffix(".json")),
            "2026_csv": s.sha256(ref),
        },
        "code": code,
        "bootstrap": BOOTSTRAP,
        "seed": SEED,
        "games_outside_2027_left_out": int((~inside).sum()),
        "drift": drift_reading(reports, codes),
        "calibration": cal,
    }
    (out / "forward-2027.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"drift": result["drift"], "calibration": cal}, indent=2))


if __name__ == "__main__":
    main()
