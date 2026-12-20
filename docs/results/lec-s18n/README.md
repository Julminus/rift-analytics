# S18n: do LEC games swing more? The registered 2025 run

**Registered reading: replicates**, with one qualifier the registration fixed in advance:
the flatter-curve half is shown by the game-level test, not by the cluster interval.

The prediction, the tests and the readings were committed in
[`docs/prereg-s18n-lec-2025.md`](../../prereg-s18n-lec-2025.md) (`596aea5`, with the script
and its tests) before any number per league or team was computed on 2025. That commit's CI run
(50686940212, created 2026-12-20T22:12:26Z) finished green at 22:15:11Z, and the run started
at 22:21:41Z by the PC's clock (about 14 to 20 s ahead of GitHub's that night): about 9 minutes
after the registration was on GitHub, 6 after its CI went green. The raw
output, [`lec-2025.json`](lec-2025.json), was committed unedited in `38c4c68`.
[`lec-2026-in-sample.json`](lec-2026-in-sample.json) is the same script on 2026, committed
with the registration; it reproduces ANALYSIS.md section 2's per-league tables exactly, and
its p-values are in-sample (LEC was picked there for being the extreme), so they are not
evidence.

## The two registered tests, 2025 (9,224 games with 15-minute data, 44 leagues)

| | LEC | All other games | Difference | One-sided permutation p (10,000) | Team-pair cluster 95% interval |
|---|---|---|---|---|---|
| **H1.** Trailing team wins, among games with a 2,000+ gold lead at 15 | **20.8%** (20 of 96) | 11.7% (410 of 3,493) | **+0.091** | **0.0085** | +0.014 to +0.183 |
| **H2.** Slope of win on gold at 15, log-odds per 1,000 | **0.463** (SE 0.073; 308 games) | 0.629 (SE 0.015; 8,916 games) | **−0.166** | **0.0073** | −0.314 to +0.025 |

- **Holm at 0.05:** H2's p (0.0073) is judged at 0.025 and passes; H1's (0.0085) at 0.05 and
  passes. Both are **supported**; neither is contradicted (opposite-direction p 0.9955 and
  0.9928). By the registered table: **replicates**.
- **The qualifier.** H1's cluster interval lies wholly above 0. H2's reaches 0 (−0.314 to
  +0.025), so, in the registration's words, H2 is "shown by the game-level test, not by the
  cluster interval: it may rest on a few team pairs".

For comparison, 2026 (where the hypothesis came from): comebacks 20.4% (33 of 162) against
11.9%, +0.085; slope 0.422 against 0.563, −0.142.

## Reported, not part of the reading

- **Ranks.** LEC's comeback rate is **2nd** of the 29 leagues with 60+ games with a 2k+ lead
  (HC first, 18 of 84, 21.4%; the registered figure, the chance of ranking first under a
  random order, is 1 in 29; post hoc, the chance of the top two is 2 in 29, about 0.07). Its
  slope is the **lowest** of the 15 leagues with 250+ games (chance 1 in 15, about 0.07). In
  2026 it was first on both, of 32 and 18.
- **Across leagues, on 2025** (section 2's two tests): the same comeback rate in all 29
  leagues is rejected (χ² = 48.9 on 28 degrees of freedom, p = 0.0086; 2026: p = 0.028); one
  slope for all 15 leagues with 250+ games is not (likelihood ratio χ² = 18.9 on 14, p = 0.17;
  2026: p = 0.27).
- Every league's numbers are in `lec-2025.json` under `descriptive`.

## What this does and doesn't say

- In 2025, as in 2026, the team behind by 2k or more at 15 won more often in LEC games than in the
  rest of the file, and a gold lead at 15 went with a smaller change in the odds of winning.
  Two seasons, the second one tested after the prediction was written down.
- The p-values compare LEC with a pooled mix of leagues that differ among themselves (2025's
  comeback rates do, p = 0.0086), so they say LEC differed from that pool, which is weaker
  than "LEC is unusual among leagues". For that, the ranks are the better guide: top two of 29
  and last of 15, each about a 0.07 chance under a random order (not a registered test; "top
  two" was framed after LEC came second).
- It doesn't say why (style, draft, format, the mix of teams, how evenly matched LEC teams
  are). It doesn't make LEC the extreme league: on comebacks it was second in 2025. And the
  slope half rests on a game-level test whose cluster interval reaches 0.
- "A lead is worth less in LEC" now has two seasons pointing the same way, but a test of one
  slope across the big leagues still doesn't reject (p = 0.17 in 2025, 0.27 in 2026), and the
  slope half isn't shown by the cluster interval. The comeback half is the firmer one.

## Post hoc, not registered

- **The pool LEC is compared with changed between seasons.** The 2025 file's 805 LPL games
  are all "partial" (no 15-minute data), so no LPL game is in 2025's analysed set (2026's
  had 536); and the Americas' top leagues are LTA N and LTA S in 2025, plus 40 games under
  `LTA` itself (LCS and CBLOL in 2026).
  Both tests compare LEC with whatever else the season holds, so this changes what "the
  others" are; it doesn't change the registered reading.
- The prereg's power figure for H1 (0.90 at 2026's full effect) used the null's variance on
  both sides; with LEC's own variance under that effect it is about 0.85 (found by a review;
  the prereg is left as committed, and power isn't part of the reading).
- LEC has fewer games with a 2k+ lead in 2025 (96 against 162 in 2026), in line with 2025's
  narrower leads overall (S18i).
