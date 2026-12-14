# Under-confident on 2025, and not explained by team strength as Elo measures it (S18i)

On the 2025 season, the 2026 win model is **under-confident**: its calibration slope is
1.18 (95% interval 1.12 to 1.23), so its probabilities sit too close to 50%. On 2026's
held-out games the slope is 0.96 (0.88 to 1.05), not shown to differ from 1. The gap between
the seasons, 0.22 (0.11 to 0.32), **persists after team strength**: with a pre-game Elo term
in the fit, the gap on rated games goes from 0.18 to 0.16, and its interval stays above 0.
So, as Elo measures it, a different mix of teams doesn't explain it. S18h's verdict ("not
shown to break") stands; this says what its negative excess log loss was.

## How it was run

As registered in [`../prereg-s18i-calibration-2025.md`](../prereg-s18i-calibration-2025.md),
committed with the script and its test at `054056f` before any number was computed. GitHub
created that commit's CI run at 2026-12-14T02:54:50Z (run 49201644076, all 6 jobs green);
the script ran after it. Model and both input files match the recorded sha256s (the 2025
file is S18h's `88224541…`, the model `c599b9d7…`).

**One bug, found after the first run, fixed, and the run repeated** (as the registration
says to). A review after the first run (output committed unedited at `7283fea`) found that
the team-pair cluster was attached to `elo.elo_before`'s output by position, but that
function re-sorts games by date and game id, so a few games sharing a timestamp took
another game's pair (about 4 of 2025's 10,044 games with a result and 8 of 2026's 9,966, by
the review's count). Point estimates and Elo were not affected, only which games the
bootstrap drew together. `425ff39` joins clusters by game id and adds a test that fails on
the old code; nothing else changed. The re-run's output, committed unedited at `862401e`
([`calibration-s18i.json`](calibration-s18i.json); the pre-commit hook normalised line
endings only), is what this page reports. Against the first run, only interval ends moved,
by 0.001 or less, and every reading is the same.

What it does: on each season's games, fit `logit P(blue wins) = a + b · logit(p)`, where `p`
is the model's prediction. `b` is the calibration slope (1 when calibrated, above 1 when the
model is too timid). On games where both teams had 10+ games that season, fit it again with
and without `elo_diff / 100`, the Elo difference before the game (S18b's rating, replayed
from each season's own file, so no game's own result or any later game enters it).
Intervals: 1,000 resamples of team pairs (all games between the same two teams), seeds 18
(2025) and 19 (2026).

## Results

| | 2025 season | 2026 held-out (16.16–16.23) | 2025 − 2026 |
|---|---|---|---|
| Games | 9,224 | 2,312 | |
| Team-pair clusters | 1,958 | 653 | |
| **Calibration slope `b`** | **1.178 (1.122 to 1.226)** | **0.960 (0.875 to 1.051)** | **0.217 (0.114 to 0.315)** |
| Intercept `a` (at p = 50%) | −0.018 (−0.062 to 0.031) | −0.049 (−0.151 to 0.052) | |
| Rated games (both teams 10+ games) | 6,908 | 2,085 | |
| Slope on rated games, no Elo (`b0`) | 1.133 (1.074 to 1.188) | 0.948 (0.863 to 1.040) | **D0 = 0.184 (0.075 to 0.290)** |
| Slope on rated games, with Elo (`b1`) | 1.066 (1.005 to 1.125) | 0.906 (0.821 to 1.000) | **D1 = 0.160 (0.050 to 0.270)** |
| Elo, per 100 points (`c`, log-odds) | 0.473 (0.399 to 0.545) | 0.381 (0.288 to 0.495) | |

Described, not part of the verdict (rated games): the standard deviation of `elo_diff` is 98
on 2025 and 112 on 2026; of `logit(p)`, 1.38 and 1.85; their correlation 0.33 and 0.38.

## The verdict, by the registered rule

1. **2025's slope interval, 1.122 to 1.226, is wholly above 1: under-confident on 2025.**
   2026's, 0.875 to 1.051, includes 1: not shown to differ from 1. The difference, 0.114 to
   0.315, is wholly above 0: **more under-confident on 2025 than on 2026's held-out games.**
2. **D0's interval (0.075 to 0.290) is above 0**, so there is a 2025-specific gap on rated
   games to explain. **D1's interval (0.050 to 0.270) is also above 0, and D1 = 0.160 is more
   than D0 / 2 = 0.092: the gap persists after team strength.** 2025's under-confidence is
   not explained by the mix of teams, as Elo measures it.

## Limits

- As registered: team pairs share teams (and leagues and patches), so these intervals are
  still somewhat too narrow. Elo is a noisy measure of strength, cold at the start of each
  season, and likely noisier on 2025's rated games (all year) than on 2026's held-out ones
  (August on). A mix effect that Elo misses is not ruled out.
- 2025 is the season before the model's. This says how the 2026 model reads 2025's games, not
  how it will read 2027's.

## Post hoc: not registered

Noticed after the run. None of it changes the verdict.

- **What 1.18 means in practice.** Through the 2025 fit, a 75% prediction comes out about
  78%, and a 90% one about 93%. Small at any one game, but steady across the season, which is
  consistent with the excess log loss being clearly below 0.
- **Clustering by team pair barely widened the intervals.** On all games, the game-level
  bootstrap gives 1.128 to 1.229 on 2025 and 0.884 to 1.052 on 2026, about the same as the
  team-pair one. So either games within a pair aren't much more alike than games across
  pairs, for this statistic, or team pairs are the wrong clusters; it doesn't say which.
- **2025's rated games are not more mismatched by Elo.** The spread of `elo_diff` is smaller on
  2025 (98) than on 2026's held-out games (112), the opposite of what "more mismatched teams"
  would predict, though cold ratings shrink the spread too. What is smaller on 2025 is the
  spread of the model's own logit (1.38 against 1.85): 2025's games reach 15 minutes with
  smaller leads, as the model weighs them. That the slope is above 1 says those leads were
  worth more on 2025 than the 2026 weights give them; why (pace of play, the patches, how
  leads were converted) is not tested.
- **Elo's own weight** is a little larger on 2025 (0.47 against 0.38 per 100 points), with
  overlapping intervals.
