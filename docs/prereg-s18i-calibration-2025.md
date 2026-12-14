# Is the 2026 model under-confident on 2025, or were 2025's games a different mix? Written before the run (2026-12-14)

S18h ([`prereg-s18h-drift-2025.md`](prereg-s18h-drift-2025.md),
[`results/drift-2025/README.md`](results/drift-2025/README.md)) found the 2026 win model
"not shown to break" on the 2025 season. Post hoc, its excess log loss there was negative
(−0.0295, 95% interval −0.0372 to −0.0220): the games went the way the model leaned more
often than its own probabilities said. Two explanations were named and neither was tested:

1. **under-confidence:** on 2025's games the model's probabilities are too close to 50%;
2. **a different mix of games:** for instance more mismatched teams, where team strength
   drives both the 15-minute lead and the result, so the lead "means more" than the model,
   which can't see the teams, says.

This file fixes how both are tested. It is written and committed before any number below is
computed, on 2025 or on 2026. What is already known: the S18h numbers quoted above, 2026's
held-out excess log loss (+0.0102, −0.0093 to 0.0297) and the S18b team-strength results on
2026. No calibration slope has been computed on either season. The 2025 file is on this
machine and was read once, by S18h's drift run; nothing else has read it. Anything decided
after the run is labelled post hoc.

## Data and model, fixed now

- **Model:** `models/oe2026/win15.joblib` (sha256 `c599b9d7…dd736446`, as S18h), the logistic
  regression on four features at 15 minutes, trained on 2026 patches 16.01–16.15. Its
  predicted probability of a blue win is `p`, clipped to [1e-6, 1 − 1e-6] as `drift.py` does.
- **2025:** the 2025 season as S18h judged it: `model.games_from_csv` on the 2025 and 2026
  files, games dated 2025-01-01 to 2025-12-31 with a patch, through `drift.split`. Expected
  9,224 games; the script stops if the count differs.
- **2026 held-out (the comparison):** the same call, games from 2026-01-01 on, which are the
  model's held-out patches 16.16–16.23. Expected 2,312 games; the script stops if not.

## Team strength, and whether it can be done without a leak

`elo.elo_before`, the S18b rating, unchanged: K = 20, start 1,500, one pool, games in date
order (ties by game id), and each game's `elo_diff` (blue minus red) is the rating **before**
that game, so a game's own result never enters its own rating. It replays every game with a
result in a season's own file (partial games too, as S18b), so a game's rating uses only
games played before it. Each season starts cold: 2025 from 2025's file alone (games dated in
2025), 2026 from 2026's file alone. No 2024 file is used, so both seasons start the same way.

A game is **rated** when both teams had played at least 10 games that season before it
(`elo.MIN_PRIOR_GAMES`, as S18b). Only rated games enter the team-strength comparison.

This is clean in the sense that matters: no result is used to rate its own game, and no
later game is used. It is not a perfect measure of strength (see limits).

## The statistics

**Logistic recalibration.** On a set of games, fit by maximum likelihood (no penalty)

    logit P(blue wins) = a + b · logit(p)

`b` is the **calibration slope** (1 for a well-calibrated model; above 1 means the
probabilities should be further from 50%, under-confidence; below 1, over-confidence). `a` is
the **calibration intercept** at p = 50% (0 when calibrated).

With team strength, on rated games only:

    logit P(blue wins) = a + b · logit(p) + c · elo_diff / 100

**Computed, for each season (2025, 2026 held-out):**

1. `a` and `b` on all of the season's games;
2. `b` on the rated games, without Elo (`b0`) and with Elo (`b1`), and `c`;
3. the differences between seasons: `b(2025) − b(2026)` on all games, `D0 = b0(2025) −
   b0(2026)` and `D1 = b1(2025) − b1(2026)` on rated games;
4. described, not part of the verdict: the rated games' count, the standard deviation of
   `elo_diff` and of `logit(p)` on rated games, and the correlation between them.

**Intervals: 95%, percentile, from a cluster bootstrap by team pair.** Games cluster: the same
two teams meet several times in a series and again later in the season, and those games are
not independent. A cluster is every game of a season between the same two teams, whichever
side each played (team ids as the loader builds them: `teamid`, or the name when the id is
empty). Each resample draws the season's clusters with replacement, as many as there are,
and keeps every game of each drawn cluster. 1,000 resamples; seed **18** for 2025, **19** for
2026. Every statistic of a season is computed on the same resamples (rated games are the
rated games inside the drawn clusters). A difference between seasons pairs resample i of
2025 with resample i of 2026 (the seasons are independent, so this draws from the difference's
distribution). For comparison only, not for the verdict, the slope on all games is also
given with a game-level bootstrap (games drawn independently, same seeds, 1,000 resamples),
so the effect of clustering on the interval width is visible.

Why team pair and not series: the file has no series id, and guessing series from dates is
a choice I'd rather not make; team pairs contain series. Why not team: a game has two teams,
so it belongs to two clusters, which needs a two-way bootstrap I'm not adding here. Team
pairs still share teams, so the intervals stay somewhat too narrow (see limits).

## What result means what, fixed now

**Question 1. Is the model under-confident on 2025?** From `b` on all 2025 games:

- interval wholly above 1: **under-confident on 2025**;
- interval wholly below 1: **over-confident on 2025**;
- otherwise: **slope not shown to differ from 1 on 2025**.

The same reading is given for 2026 held-out. And from `b(2025) − b(2026)`: interval wholly
above 0, **more under-confident on 2025 than on 2026's held-out games**; wholly below 0, less;
otherwise **not shown to differ between seasons**.

**Question 2. Is it the mix of games?** Adding Elo changes the slope in any season (the model
is team-blind, and S18b found Elo adds a little to the four features), so the test is
whether the gap **between** seasons survives Elo, not whether `b1` is 1. On rated games:

- if `D0`'s interval is not wholly above 0, there is no 2025-specific gap on rated games to
  explain: **question 2 can't be answered here**; the numbers are reported;
- else, if `D1`'s interval is wholly above 0 and `D1 ≥ D0 / 2`: **the gap persists after team
  strength**: 2025's under-confidence is not explained by the mix of teams, as Elo measures it;
- else, if `D1`'s interval reaches 0 or below and `D1 ≤ D0 / 2`: **the gap is mostly explained
  by team strength**, which supports "a different mix of games";
- otherwise: **partly explained, inconclusive**, with both numbers.

Neither answer changes S18h's verdict ("not shown to break"), which stands as registered.

## Code and how it runs

[`scripts/calibration_s18i.py`](../scripts/calibration_s18i.py), with its test
`tests/test_calibration_script.py`, committed in the same commit as this file, before the run.
Run once from the repository root:

    uv run --no-sync python scripts/calibration_s18i.py --json docs/results/calibration-s18i.json

Its JSON is committed unedited (the pre-commit hook may normalise line endings). If the run
fails on a bug, only the bug is fixed, the fix is committed and named, and the run repeats;
no statistic, seed or rule here changes. The order is checked outside this machine by the
time GitHub creates the CI run for the registration commit.

## Limits, stated now

- **Clustering is only partly handled.** Team pairs share teams (and teams share leagues and
  patches), so the intervals are still somewhat too narrow; a reading that only just clears
  a line should be read as weaker than it looks.
- **Elo is a noisy measure of strength.** Ratings start cold each season and need games to
  settle; the 10-game minimum drops each team's first games. 2025's rated games span the
  whole season, cold early months included, while 2026's held-out games (August on) meet
  settled ratings, so Elo is likely a better measure on 2026 than on 2025. A gap that
  survives Elo may still be a mix effect that Elo misses; the result says "as Elo measures
  it".
- **Rated games are a subset.** Question 2 is answered on them, not on every game; their count
  is reported.
- **One season against one held-out set**, both from the same data source; 2025 is the season
  before the model's, not after it.
- **League-blind by design.** Nothing is computed or reported per league, region or team.
  Team ids are used only to build Elo and the bootstrap clusters.
