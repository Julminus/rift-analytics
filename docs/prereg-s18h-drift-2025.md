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
