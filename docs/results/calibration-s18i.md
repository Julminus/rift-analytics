# Under-confident on 2025, and not explained by team strength as Elo measures it (S18i)

**Registered result.** On the 2025 season, the 2026 win model's calibration slope is 1.18
(95% interval 1.12 to 1.23), so by the registered rule it is under-confident there: its
probabilities sit too close to 50%. On 2026's held-out games the slope is 0.96 (0.88 to
1.05), not shown to differ from 1, and the gap between the seasons is 0.22 (0.11 to 0.32).
The Elo test ran on rated games: there **the gap (0.18) persists after a pre-game Elo term
(0.16)**, with its interval above 0. So the mix of teams, as Elo measures it, doesn't explain
it. S18h's verdict ("not shown to break") stands.

**Post hoc, not registered: what it matches.** 2025's 15-minute leads were about 20% smaller
than the training games' (standard deviation of the gold difference 2,560 against 3,130) and
meant about as much, slightly less (rescaled slope 0.94, 0.90 to 0.98). The model reads
leads in 2026 units: a 2025 lead of the same rank was smaller in gold, so the model gave it
less weight than it earned. With each season's features rescaled to the training spread (no
result used), the slope is 0.94 (0.90 to 0.98) on 2025 and 0.99 on 2026, and the gap is no
longer shown (−0.047, −0.150 to 0.051). That is consistent with 2025's leads being narrower
for reasons this can't identify (pace, economy, meta, or a different mix of games in the
file), not with a model that is timid in general, nor with the mix of teams (as Elo measures
it). "Under-confident" describes the result; it doesn't explain it.

## How it was run

As registered in [`../prereg-s18i-calibration-2025.md`](../prereg-s18i-calibration-2025.md),
committed with the script and its test at `054056f` before any number was computed. What
GitHub shows: the registration was on GitHub by 2026-12-14T02:54:50Z (its CI run 49201644076,
all 6 jobs green), and the first results were pushed by 02:57:36Z (CI run 49201961508). Model
and both input files match the recorded sha256s (the 2025 file is S18h's `88224541…`, the
model `c599b9d7…`).

**One bug, found after the first run, fixed, and the run repeated.** A review after the first
run (output committed unedited at `7283fea`) found that the team-pair cluster was attached to
`elo.elo_before`'s output by position, but that function re-sorts games by date and game id,
so a few games sharing a timestamp took another game's pair (about 4 of 2025's 10,044 games
with a result and 8 of 2026's 9,966, by the review's count). Point estimates and Elo were not
affected, only which games the bootstrap drew together. `425ff39` joins clusters by game id
and adds a test that fails on the old code; nothing else changed. The prereg's bug clause
covers a run that fails; applying it to a silent bug found by review after the results were
seen is an extension, disclosed here. The first output stays committed and gives the same
readings. The re-run's output, committed unedited at `862401e`
([`calibration-s18i.json`](calibration-s18i.json); the pre-commit hook normalised line
endings only), is what this page reports. Against the first run, only interval ends moved,
by 0.002 or less: bootstrap noise from the reordered clusters.

What it does: on each season's games, fit `logit P(blue wins) = a + b · logit(p)`, where `p`
is the model's prediction. `b` is the calibration slope (1 when calibrated, above 1 when the
probabilities should be further from 50%). On games where both teams had 10+ games that
season, fit it again with and without `elo_diff / 100`, the Elo difference before the game
(S18b's rating, replayed from each season's own file, so no game's own result or any later
game enters it). Intervals: 1,000 resamples of team pairs (all games between the same two
teams), seeds 18 (2025) and 19 (2026).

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
  still somewhat too narrow. A mix effect that Elo misses is not ruled out.
- **Cold Elo leans toward "persists".** 2025's ratings start cold in January, so many rated
  2025 games (January to July) rest on as few as 10 games per team. A noisier Elo absorbs less
  of the team effect, which pushes D1 toward D0, that is toward "persists". Post hoc checks
  (below) show it holds anyway: with 20 or 40 prior games, and on 2025's August to December
  games only (the months 2026's held-out games cover), D1 stays above 0.
- **One pool.** Elo puts every league in one pool, and teams from different leagues rarely
  meet, so strength differences between leagues are barely measured.
- **`b1` is not a pure calibration slope.** Adding a term correlated with `logit(p)` lowers
  its coefficient on its own, which is why 2026's drops from 0.948 to 0.906 even though its
  slope is near 1. That is why the rule compares seasons (D0, D1), not `b1` with 1.
- 2025 is the season before the model's. This says how the 2026 model reads 2025's games, not
  how it will read 2027's.

## Post hoc: not registered

Asked after the registered result was seen. Every number here comes from
[`scripts/posthoc_s18i.py`](../../scripts/posthoc_s18i.py) (`65a8249`), output committed
unedited at `3a48df6` ([`calibration-s18i-posthoc.json`](calibration-s18i-posthoc.json)),
with S18i's data, clusters, seeds and resamples. A re-run writes the same file. None of it
changes the verdict above.

**2025's leads were smaller.** Standard deviations of the four features and of the model's
logit, all games:

| | 2025 (9,224) | 2026 training (7,474) | 2026 held-out (2,312) |
|---|---|---|---|
| Gold difference at 15 | 2,560 | 3,130 | 3,270 |
| XP difference at 15 | 1,935 | 2,565 | 2,672 |
| CS difference at 15 | 37.8 | 46.9 | 45.5 |
| Kill difference at 15 | 3.67 | 4.26 | 4.72 |
| Model's `logit(p)` | 1.43 | 1.82 | 1.88 |
| Mean total gold at 15 (both teams) | 49,955 | 53,297 | 53,571 |
| Mean total kills by 15 | 8.91 | 9.90 | 10.85 |

2025's games had less gold and fewer kills by 15 minutes, and the differences between the
teams were about 20% narrower.

**Rescaled, the gap is no longer shown.** Each season's four features multiplied by the training spread
over that season's spread (feature by feature; no result used), then through the model:

| Calibration slope | 2025 | 2026 held-out | 2025 − 2026 |
|---|---|---|---|
| As registered | 1.178 (1.122 to 1.226) | 0.960 (0.875 to 1.051) | 0.217 (0.114 to 0.315) |
| Features rescaled | 0.944 (0.899 to 0.982) | 0.991 (0.903 to 1.083) | −0.047 (−0.150 to 0.051) |

The intervals hold the rescale factors and the decile weights below fixed (estimated once
from the full data), so they ignore that small uncertainty.

Rescaled, 2025's slope is a little below 1, so same-rank leads meant slightly less in 2025.
The rescale is close to arithmetic: the model's logit is linear in the features, so it
mostly rescales the logit, and 1.178 × 1.426 / 1.818 = 0.92, near 0.944 (on 2026,
0.960 × 1.877 / 1.818 = 0.99). What it really shows is that per standard deviation of the
model's logit, results separate about as much in both seasons. It is a description, not
a test and not a fix: the rescale uses each season's own spread, which a model can only
know after the season.

**Not range restriction, not one part of the season.** 2026's held-out games reweighted so
their `logit(p)` deciles hold 2025's shares: slope 0.957 (0.865 to 1.050), so 2025's narrower
spread of predictions doesn't make the slope by itself. 2025 by half of the year: January to
July 1.185 (1.118 to 1.242, 6,541 games), August to December 1.158 (1.068 to 1.248); with
S18h's months (excess log loss negative in all ten judged months), the slope is not
shown to differ between the halves. One slope is also a summary: 1.126 (1.048 to 1.195) on 2025's closer calls
(|logit(p)| under 1.5, 6,797 games) and 1.235 (1.158 to 1.319) beyond.

**Unrated games.** On games where a team had fewer than 10 prior games, the slope is 1.316
(1.208 to 1.430; 2,316 games) on 2025 and 1.074 (0.782 to 1.509; 227) on 2026. Elo's share of
the gap on rated games, D0 − D1, is 0.024 (0.001 to 0.046), from the same resamples: small,
just above 0.

**Question 2 under other choices.**

| Rated games | 2025 `b0` / `b1` | 2026 `b0` / `b1` | D0 | D1 |
|---|---|---|---|---|
| 10+ prior games (registered) | 1.133 / 1.066 | 0.948 / 0.906 | 0.184 (0.075 to 0.290) | 0.160 (0.050 to 0.270) |
| 20+ prior games | 1.170 / 1.109 | 0.929 / 0.884 | 0.241 (0.124 to 0.352) | 0.224 (0.107 to 0.333) |
| 40+ prior games | 1.116 / 1.071 | 0.917 / 0.878 | 0.199 (0.064 to 0.338) | 0.194 (0.054 to 0.333) |
| 2025 August to December only (10+) | 1.143 / 1.105 | 0.948 / 0.906 | 0.195 (0.056 to 0.330) | 0.199 (0.062 to 0.332) |

Rated games: 5,177 and 2,761 on 2025 at 20 and 40 (1,952 and 1,571 on 2026); 2,429 in
2025's August to December. D1 stays above 0 in every row.

**2025's rated games are not more mismatched by Elo.** The spread of `elo_diff` is smaller on
2025 (98) than on 2026's held-out games (112), the opposite of what "more mismatched teams"
would predict, though cold ratings shrink the spread too. Elo's own weight is a little larger
on 2025 (0.47 against 0.38 per 100 points), with overlapping intervals.

**What 1.18 means in practice.** Through the 2025 fit, a 75% prediction comes out about 78%,
and a 90% one about 93%.

**Next.** This reading was found on 2025, so it can't be registered on 2025. On 2027, register
first: the calibration slope with the features as they come and standardised within the
season.
