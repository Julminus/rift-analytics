# A v2 drift alert rule, fixed on 2026 before any 2025 game is seen (2026-12-14)

The 2025 Oracle's Elixir file is not on this machine (Google Drive refuses the download so
far), so no 2025 game has been read by this code or by me. That is the moment a rule for
2025 can be fixed honestly. This file is committed in two steps: part 1 (targets, search,
selection) before the search runs, part 2 (the chosen rule and how it will be applied to
2025) after the search and before any 2025 data exists. Nothing in either part changes once
committed; anything decided later is labelled post hoc.

## Part 1. Targets and search, written before the search

**Why a v2.** The S18f rule ([`prereg-s18f-drift.md`](prereg-s18f-drift.md)) missed two of
its own pre-registered targets on 300-game batches of 2026: false alarms 7.0% (target ≤ 5%)
and power against gold ×1.5 75.5% (target ≥ 80%). v1 stays as committed and reproducible
(`drift --rule v1`, which stays the default); v2 is a new rule, not a
correction of v1's results.

**Targets, on 2026 only** (the production model `models/oe2026/win15.joblib`, trained on
16.01–16.15; batches drawn from its held-out games, from the raw 2026 CSV):

1. false alarms (unchanged batches that alert) **≤ 5%**;
2. power against `gold_diff_15` × 1.5 (results kept) **≥ 80%**.

The other S18f breaks (gold ×1.25 and ×2, results flipped 5/10/20%, blue's wins cut 10/20%)
are reported for the chosen rule, not targeted.

**Search and held-out games.** The 2,312 held-out games are split by time, so the held-out
part is also later than what the search saw:

- search: patches 16.16 and 16.17 (1,402 games);
- held-out: patches 16.18, 16.20, 16.22 and 16.23 (910 games), touched once, by the chosen
  rule only.

On each part: 200 batches of n games, drawn without replacement within a batch (seed 18 for
search, 20 for held-out), each checked as drawn and with gold × 1.5 (and, for the chosen
rule, every other break, break seed 19), with 1,000 bootstrap resamples (seed 18) as in v1.
Batches overlap (a 600-game batch is 43% of the search games and 66% of the held-out ones),
so the 200 are not independent and each rate is less certain than 200 independent batches
would make it.

**The grid (16 rules).** PSI ≥ 0.25 (A) and |calibration-in-the-large| ≥ 0.05 (C) stay as in
v1. What varies:

- the minimum batch, n ∈ {300, 400, 500, 600} (batches are drawn at exactly n, the hardest
  size the rule accepts);
- the interval for B and C: 95% (as v1), or 97.5% (a Bonferroni split of 5% across the two
  interval-based signals);
- the excess log loss threshold for B: 0.02 (as v1) or 0.03.

**Selection, fixed now.** Among the rules that meet both targets on the search games, the
one with the smallest n (so more 2025 months and patches can be judged); ties broken by the
lower false-alarm rate, then by the higher power, then by the rule nearer v1 (95% before
97.5%, 0.02 before 0.03). If no rule meets both, that is reported as the result, and the
rule registered is the one with the highest power among those with false alarms ≤ 5% (false
alarms come first: a check that cries wolf on a good model gets ignored), with its miss
stated. The chosen rule is then run once on the held-out games and reported as it comes
out, met or missed.

## Part 2. What the search found, and the rule registered for 2025

Written after the search (`scripts/drift_s18h.py`, results in
[`results/drift-s18h.json`](results/drift-s18h.json), code at commit `5ca2c34`) and before
any 2025 game exists on this machine.

**The search, on 16.16–16.17** (200 batches each; false alarms / power against gold ×1.5):

| Minimum batch | 95% intervals | 97.5% intervals |
|---|---|---|
| 300 | 5.5% / 72.5% | 3.5% / 62.0% |
| **400** | **2.5% / 85.5%** | 0.5% / 75.0% |
| 500 | 3.5% / 94.5% | 2.0% / 90.0% |
| 600 | 3.0% / 98.0% | 0.5% / 96.0% |

The excess log loss threshold, 0.02 or 0.03, made no difference to any batch: at 300 games
and more, an excess whose interval is above 0 is already above 0.03, so B is decided by its
interval, not its threshold. The table shows each pair once.

**Chosen, by the rule of part 1: v2 = v1's thresholds, judged only on 400 or more games**
(PSI ≥ 0.25; excess log loss ≥ 0.02 with its 95% interval above 0; |calibration-in-the-large|
≥ 0.05 with its 95% interval excluding 0). It meets both targets on the search games: 5 of
200 unchanged batches alerted (2.5%, Wilson 95% interval 1.1% to 5.7%), all through B; 171 of
200 gold ×1.5 batches did (85.5%, 80.0% to 89.7%), so the power target is met with no room
to spare. The cheaper option, the same rule on 300 games, missed false alarms by one batch
(11 of 200).

**Held-out, 16.18–16.23** (910 games, never used in the search; 200 batches of 400, seed 20;
each batch is 44% of these games, so the batches overlap heavily):

| Break | Search batches | Held-out batches |
|---|---|---|
| none (false alarms) | 2.5% | **1.0%** (2 of 200, both C) |
| gold ×1.25 | 40.5% | 23.5% |
| gold ×1.5 (power target) | 85.5% | **97.0%** |
| gold ×2 | 100% | 100% |
| results flipped 5% / 10% / 20% | 61.5 / 96.5 / 100% | 61.5 / 99.5 / 100% |
| blue's wins cut 10% / 20% | 90.5 / 100% | 99.0 / 100% |

Both targets hold on the held-out games. v2 changes no threshold, so it makes nothing easier
or harder to alert on; it declines to judge batches under 400 games, which is where v1's
false alarms came from (S18f, post hoc: 13.5% at 100 games). On the 2026 windows of S18f
nothing changes but the verdicts of small batches: no alert anywhere, and 16.20 (320 games)
and November (109) join 16.22, 16.23 and December as "too few games".

### How v2 will be applied to 2025, fixed now

- **Rule and code:** `RULES["v2"]` in `src/rift_analytics/drift.py` as of `5ca2c34`, through
  `rift-analytics drift --rule v2`. 1,000 bootstrap resamples, seed 18, as in v1.
- **Model:** `models/oe2026/win15.joblib`, the logistic regression fitted on 2026 patches
  16.01–16.15 (sha256 `c599b9d7e6126a126f9b025f6c78529510c98e1054ceadfcd32fcb20dd736446`; it
  is not in git, and S18f showed that re-fitting it from the 2026 CSV gives identical
  predictions). Reference: its 7,474 training games, read from the 2026 CSV.
- **Data:** the 2025 Oracle's Elixir CSV as downloaded, unedited, read with the 2026 CSV
  (`--csv <2025 file> <2026 file>`). Games without a patch are left out, as in training. If
  the reader can't parse the 2025 file, only the reader is fixed, and that is reported.
- **Batches:**
  1. **the 2025 season** (primary): `--since 2025-01-01 --until 2026-01-01` (the 2026 file
     starts on 2026-01-08, so this is 2025's games only);
  2. **each calendar month of 2025**: `--since YYYY-MM-01 --until` the first of the next month;
  3. **each 2025 patch**, by the name in the file's `patch` column (`--patch`; no 2025 name can
     be one of 2026's 16.NN).

  A batch under 400 games gets "too few games" and is listed, not judged.
- **Expected if the model holds:** no alert on the season; months and patches alert about as
  often as 2026's unchanged batches (2.5% on the search games, 1% on the held-out ones).
- **What counts as "the model broke":**
  - **broke:** the season batch alerts through B or C (its predictions are worse than it
    expects, or biased toward one side);
  - **the game moved, the model held:** the season alerts only through A (a feature's PSI),
    with B and C quiet; reported as drift in the game, not a broken model;
  - **part of 2025 broke:** the season doesn't alert, but at least k of the m judged months
    do, where k is the smallest count with a chance under 5% if each month alerted
    independently 5% of the time (k = 2 for m ≤ 7, k = 3 for m from 8 to 14); the months are
    named. Patches are reported, not counted (they overlap the months);
  - otherwise: **not shown to break**, with the season's excess log loss and
    calibration-in-the-large and their intervals, so a near miss is visible.
- **Limits, stated now:** 2025 is the season before the model's, not after it, so this tests
  whether the 2026 model carries to another season, the nearest test until 2027 exists. The
  2026 rates above come from overlapping batches of one season's games, so they are less
  certain than their 200 batches suggest. If the model broke, the next step is to re-train
  on 2025 and say so; that is not part of this registration.

## Part 3. After the first review, still before any 2025 data (post hoc on 2026)

A fresh review of parts 1 and 2 found the 2026 evidence weaker than worded and the 2025
plan short of a runnable command. Parts 1 and 2 stay as committed; this part corrects them.

**On the 2026 numbers (post hoc):**

- "Never used in the search" is too strong. The grid searched only 16.16–16.17, but S18f's
  post-hoc sweep of false alarms by batch size, which suggested trying larger minimum
  batches, used all 2,312 held-out games, 16.18–16.23 included. And S18f had already found
  16.18 (539 games) and 16.20 (320), most of the held-out pool, "ok" before part 1 was
  written, so the held-out 1.0% largely repeats a verdict that was known.
- The held-out power, 97.0%, is not the same signal as the search's 85.5%. On the held-out
  gold ×1.5 batches PSI (A) fired in 153 of 200 and excess log loss (B) in 161 (80.5%); on
  the search batches A fired in 2 and B in 171. B barely held its level (85.5% to 80.5%); A
was the gain.
- The Wilson intervals in part 2 treat the 200 batches as independent; they are not (each
  400-game batch is 29% of the search games and 44% of the held-out ones), so the true
  uncertainty is wider than those intervals.
- "An excess whose interval is above 0 is already above 0.03" was seen in these batches, not
  shown in general. And v2 does change what can alert: a batch of 100 to 399 games, which v1
  judged, now cannot alert at all.
- In `choose()`, if the fallback had been needed, ties on power would have gone to the rule
  earlier in the grid. Part 1 didn't say so; the fallback was not used.

**The 2025 run, as one script** (revised after a second review, still before any 2025 data:
the first version's commands had placeholders and no output folder).
[`scripts/drift_2025.sh`](../scripts/drift_2025.sh), from the repository root in Git Bash,
runs `rift-analytics drift --rule v2 --model models/oe2026/win15.joblib` with
`--csv <2025 file> <2026 file>` on the season (`--since 2025-01-01 --until 2026-01-01`), each
of the 12 months (`--since 2025-MM-01 --until` the next first of the month) and each patch
named in the 2025 file (`--patch`, within the same dates). It writes one JSON report per
batch to `docs/results/drift-2025/` and every batch's exit code to `exit-codes.txt` there:
0 ok, 3 alert, 4 too few games, 1 an error (for instance no game in the batch), which is
listed and not judged. Tried on 2026 (`YEAR=2026`, the 2026 file as the new one): the season
(2,312 games), August to October and 16.16–16.18 "ok", November, December, 16.20, 16.22 and
16.23 "too few games", and the training months and patches exit 1, as they should.

**The decision rule, completed:**

- Only B or C counts toward "broke", for the season and for a month alike; a month that
  alerts only through A is reported as drift in the game and doesn't count toward k.
- The season and the months are both read, always. If the season alerts through B or C:
  "broke". Otherwise, if at least k judged months alert through B or C: "part of 2025 broke"
  (named), whatever A did on the season. Otherwise, if the season alerts through A: "the game
  moved, the model held". Otherwise: "not shown to break".
- A month is judged when its verdict is not "too few games" and it ran (exit 0 or 3); m
  counts those. A month under 400 games still lists reasons, and they don't count.
- With 0 or 1 judged months, k = 2 can't be reached, and only the season decides.
