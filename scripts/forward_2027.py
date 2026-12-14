"""S18k: the 2027 forward test, registered in docs/prereg-s18k-2027.md before any 2027 game
existed. One command runs all of it on the registered files:

    uv run --no-sync python scripts/forward_2027.py

1. the v2 drift run of S18h on 2027 (the season, each month, each patch), one JSON report per
   batch as `rift-analytics drift --rule v2` prints it, and each batch's exit code;
2. the calibration slope of the 2026 model on 2027, with the features as they come and
   standardised within 2027, with team-pair cluster bootstrap intervals as S18i;
3. the registered readings of both, in forward-2027.json.

It refuses to run before 2028-01-08, on any model or 2026 file but the registered ones
(sha256), on a 2027 file other than the one whose sha256 it recorded at its first read, or on
a file holding a game dated outside 2027. `--stand-in DIR` runs the same code on DIR's files
(synthetic, for the tests), skipping the date and sha256 checks, and writes to DIR/out.

League-blind: team ids are used only for the bootstrap clusters; nothing is per league or team.
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import sys
from datetime import UTC, date, datetime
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
SINCE, UNTIL = "2027-01-01", "2028-01-01"
RUN_FROM = date(2028, 1, 8)
SEED = 27
BOOTSTRAP = 1_000
EQUIVALENCE = (0.85, 1.15)  # the standardised slope's interval must sit inside this


def today() -> date:
    return datetime.now(UTC).date()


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


def lead_reading(b_raw: float, ci_raw: list[float], b_std: float, ci_std: list[float]) -> str:
    """The registered reading of the lead-compression question."""
    if ci_raw[0] <= 1 <= ci_raw[1]:
        return "not tested: the slope as the features come is not shown to differ from 1"
    if abs(b_std - 1) > abs(b_raw - 1) / 2:
        return "lead compression does not replicate"
    if EQUIVALENCE[0] <= ci_std[0] and ci_std[1] <= EQUIVALENCE[1]:
        return "lead compression replicates"
    return "inconclusive"


def record_input(path: Path, out: Path) -> dict[str, Any]:
    """The 2027 file's sha256, size and modification time, written to out/input.json at the
    first read; a later run on a file with another sha256 is refused."""
    record = {
        "file": path.name,
        "sha256": s.sha256(path),
        "bytes": path.stat().st_size,
        "modified_utc": datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(),
        "first_read_utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    first = out / "input.json"
    if first.exists():
        kept = json.loads(first.read_text(encoding="utf-8"))
        if kept["sha256"] != record["sha256"]:
            raise SystemExit(
                f"refused: {path} has sha256 {record['sha256']}, but the first read recorded "
                f"{kept['sha256']} in {first}"
            )
        return dict(kept)
    out.mkdir(parents=True, exist_ok=True)
    first.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record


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
        except ValueError as exc:  # the CLI prints this to stderr and exits 1
            (out / f"{name}.json").write_text("", encoding="utf-8")
            codes[name] = 1
            print(f"{name}: error: {exc}", file=sys.stderr)
            continue
        found = drift.check(model, reference, batch, rule="v2")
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
    over its 2027 SD; no result used). Team-pair cluster bootstrap, both fits on each draw."""
    x = list(FEATURES)
    factors = training[x].std() / batch[x].std()
    p = model.predict_proba(batch[x])[:, 1]
    q = np.clip(model.predict_proba(batch[x] * factors)[:, 1], 1e-6, 1 - 1e-6)
    d = s.season_frame(batch, p, results).merge(
        pd.DataFrame({"gameid": batch["gameid"], "lp_std": np.log(q / (1 - q))}),
        on="gameid",
        validate="1:1",
    )
    y = d["blue_win"].to_numpy(float)
    lp, lp_std = d["lp"].to_numpy(float), d["lp_std"].to_numpy(float)

    def fit(i: np.ndarray) -> list[float]:
        one = np.ones(len(i))
        (a, b), _, _ = logit_fit(np.column_stack([one, lp[i]]), y[i])
        (a2, b2), _, _ = logit_fit(np.column_stack([one, lp_std[i]]), y[i])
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
    raw, std = stats["slope"], stats["slope_standardised"]

    def sd_logit(f: pd.DataFrame) -> float:
        r = np.clip(model.predict_proba(f[x])[:, 1], 1e-6, 1 - 1e-6)
        return round(float(np.std(np.log(r / (1 - r)), ddof=1)), 4)

    return {
        "games": len(d),
        "clusters": int(d["cluster"].nunique()),
        **stats,
        "reading_as_they_come": s.q1(*raw["ci95"]),
        "reading_standardised": s.q1(*std["ci95"]),
        "lead_compression": lead_reading(raw["value"], raw["ci95"], std["value"], std["ci95"]),
        "described": {
            "factors_training_sd_over_2027_sd": {k: round(float(v), 4) for k, v in factors.items()},
            "sd_2027": {k: round(float(batch[k].std()), 2) for k in x},
            "sd_training": {k: round(float(training[k].std()), 2) for k in x},
            "sd_logit_p_2027": sd_logit(batch),
            "sd_logit_p_training": sd_logit(training),
        },
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--stand-in", type=Path, help="run on this folder's synthetic files")
    args = ap.parse_args(argv)
    if args.stand_in is None:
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
        if s.sha256(ref) == SHA256["2026_csv"]:
            raise SystemExit("refused: a stand-in run can't read the registered 2026 file")
    if not new.exists():
        raise SystemExit(f"refused: {new} doesn't exist yet")
    record = record_input(new, out)
    alone = games_from_csv([new])
    outside = alone[(alone["game_date"] < SINCE) | (alone["game_date"] >= UNTIL)]
    if len(outside):
        raise SystemExit(f"refused: {len(outside)} games in {new} are dated outside 2027")
    meta = json.loads(model_path.with_suffix(".json").read_text(encoding="utf-8"))
    model = joblib.load(model_path)
    games = games_from_csv([new, ref])  # as S18h: the new file, then the training season's
    patches = sorted(alone["patch"].dropna().unique())
    reports, codes = run_drift(games, meta["trained_on_patches"], model, patches, out)
    training, batch = drift.split(games, meta["trained_on_patches"], since=SINCE, until=UNTIL)
    result = {
        "prereg": "docs/prereg-s18k-2027.md",
        "stand_in": args.stand_in is not None,
        "input": record,
        "model_sha256": s.sha256(model_path),
        "2026_csv_sha256": s.sha256(ref),
        "bootstrap": BOOTSTRAP,
        "seed": SEED,
        "drift": drift_reading(reports, codes),
        "calibration": calibration(batch, training, model, s.season_results(new, SINCE, UNTIL)),
    }
    (out / "forward-2027.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"drift": result["drift"], "calibration": result["calibration"]}, indent=2))


if __name__ == "__main__":
    main()
