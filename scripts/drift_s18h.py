"""S18h: choose a v2 drift rule on 2026 alone, as pre-registered in docs/prereg-s18h-drift-2025.md.

A 16-rule grid (minimum batch x interval level x excess log loss threshold) is scored on
batches of the held-out patches 16.16-16.17 (false alarms, power against gold x1.5); the
selection rule picks one; it is then scored once on batches of 16.18-16.23, which the search
never saw.

    uv run python scripts/drift_s18h.py --json docs/results/drift-s18h.json
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from drift_s18f import BREAKS, Break  # scripts/ is on sys.path when run as a script

from rift_analytics import drift
from rift_analytics.model import FEATURES, games_from_csv

CSV = Path("data/raw/2026_LoL_esports_match_data_from_OraclesElixir.csv")
SEARCH_PATCHES = ["16.16", "16.17"]
BATCHES = 200
SIZES = (300, 400, 500, 600)
GRID = {
    f"n{n} {100 - 100 * a:g}% excess {e}": drift.Rule(0.25, e, 0.05, n, a)
    for n in SIZES
    for a in (0.05, 0.025)
    for e in (0.02, 0.03)
}
TARGET_FALSE_ALARMS, TARGET_POWER = 0.05, 0.80


def score(
    model: Any,
    reference: pd.DataFrame,
    pool: pd.DataFrame,
    n: int,
    seed: int,
    breaks: dict[str, Break],
    rules: dict[str, drift.Rule],
) -> dict[str, dict[str, Any]]:
    """For each break and rule: the share of `BATCHES` n-game batches of `pool` that alert,
    and in how many each part (A, B, C) fired. Every rule sees the same batches."""
    draws = np.random.default_rng(seed)
    batches = [draws.choice(len(pool), n, replace=False) for _ in range(BATCHES)]
    ref = {f: reference[f].to_numpy(float) for f in FEATURES}
    out: dict[str, dict[str, Any]] = {}
    for name, brk in breaks.items():
        rng = np.random.default_rng(19)  # the same breaks of the same batches for every rule
        alerts, fired = Counter[str](), {r: Counter[str]() for r in rules}
        for i in batches:
            b = brk(pool.iloc[i].reset_index(drop=True), rng)
            y = b["blue_win"].to_numpy(float)
            p = model.predict_proba(b[list(FEATURES)])[:, 1]
            psis = {f: drift.psi(ref[f], b[f].to_numpy(float)) for f in FEATURES}
            perf = {a: drift.performance(y, p, alpha=a) for a in {r.alpha for r in rules.values()}}
            for key, rule in rules.items():
                reasons = drift.reasons(rule, psis, perf[rule.alpha])
                alerts[key] += bool(reasons)
                fired[key].update({reason[0] for reason in reasons})
        out[name] = {
            key: {
                "alert_rate": round(alerts[key] / BATCHES, 3),
                "batches_where_each_rule_fired": {k: fired[key][k] for k in "ABC"},
            }
            for key in rules
        }
        print(n, name, {k: v["alert_rate"] for k, v in out[name].items()})
    return out


def choose(search: dict[str, dict[str, float]]) -> tuple[str, bool]:
    """The pre-registered selection: (rule, whether it meets both targets)."""
    order = list(GRID)  # alpha 0.05 before 0.025, excess 0.02 before 0.03 within each n

    def key(k: str) -> tuple[float, ...]:
        r = search[k]
        return (GRID[k].min_games, r["false_alarms"], -r["power"], order.index(k))

    meets = [k for k, r in search.items() if r["false_alarms"] <= TARGET_FALSE_ALARMS]
    both = [k for k in meets if search[k]["power"] >= TARGET_POWER]
    if both:
        return min(both, key=key), True
    # Ties on power go to the rule earlier in the grid (not in part 1; the fallback wasn't used).
    fallback = max(meets, key=lambda k: (search[k]["power"], -order.index(k))) if meets else None
    if fallback is None:
        raise SystemExit("no rule in the grid keeps false alarms at or under 5%")
    return fallback, False


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--csv", type=Path, default=CSV)
    ap.add_argument("--model", type=Path, default=Path("models/oe2026/win15.joblib"))
    ap.add_argument("--json", type=Path, required=True)
    args = ap.parse_args()
    meta = json.loads(args.model.with_suffix(".json").read_text(encoding="utf-8"))
    model = joblib.load(args.model)
    reference, held_out = drift.split(games_from_csv([args.csv]), meta["trained_on_patches"])
    in_search = held_out["patch"].isin(SEARCH_PATCHES)
    search_pool = held_out[in_search].reset_index(drop=True)
    test_pool = held_out[~in_search].reset_index(drop=True)
    targeted = {k: BREAKS[k] for k in ("none", "gold x1.5")}

    search: dict[str, dict[str, Any]] = {}
    for n in SIZES:
        rules = {k: r for k, r in GRID.items() if r.min_games == n}
        scored = score(model, reference, search_pool, n, 18, targeted, rules)
        for k in rules:
            search[k] = {
                "false_alarms": scored["none"][k]["alert_rate"],
                "power": scored["gold x1.5"][k]["alert_rate"],
                "fired_unchanged": scored["none"][k]["batches_where_each_rule_fired"],
                "fired_gold_x1.5": scored["gold x1.5"][k]["batches_where_each_rule_fired"],
            }
    chosen, met = choose(search)
    rule = GRID[chosen]
    print("chosen", chosen, rule, "meets both targets" if met else "MISSES a target")

    # The chosen rule on every break, on the search batches and on the held-out ones.
    on_search = score(model, reference, search_pool, rule.min_games, 18, BREAKS, {chosen: rule})
    on_held_out = score(model, reference, test_pool, rule.min_games, 20, BREAKS, {chosen: rule})
    res = {
        "prereg": "docs/prereg-s18h-drift-2025.md",
        "model": args.model.as_posix(),
        "targets": {
            "false_alarms_at_most": TARGET_FALSE_ALARMS,
            "power_gold_x1.5_at_least": TARGET_POWER,
        },
        "pools": {
            "search": {"patches": SEARCH_PATCHES, "games": len(search_pool), "seed": 18},
            "held_out": {
                "patches": sorted(test_pool["patch"].unique()),
                "games": len(test_pool),
                "seed": 20,
            },
        },
        "batches": BATCHES,
        "bootstrap": drift.BOOTSTRAP,
        "break_seed": 19,
        "grid": {k: r._asdict() for k, r in GRID.items()},
        "search": search,
        "chosen": {"name": chosen, "rule": rule._asdict(), "meets_both_targets_on_search": met},
        "chosen_on_search_batches": {k: v[chosen] for k, v in on_search.items()},
        "chosen_on_held_out_batches": {k: v[chosen] for k, v in on_held_out.items()},
    }
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
