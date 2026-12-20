# Do LEC games swing more? The 2026 hint, tested on 2025. Written before the run (2026-12-21)

[`ANALYSIS.md`](../ANALYSIS.md#2-that-lead-means-less-in-this-league-does-it) section 2
noticed two things about the LEC in 2026, in the same data they came from:

- the **highest comeback rate** from 2,000+ gold down at 15 minutes: 33 of 162 games,
  **20.4%** (14.9–27.2%), first of the 32 leagues with 60+ such games (all games: 12.2%);
- the **flattest gold-lead curve**: a slope of **0.422** log-odds per 1,000 gold at 15
  (0.313–0.530; a side-neutral +2k lead modelled at 69.9%), last of the 18 leagues with 250+
  games (all games: 0.557).

Neither was a finding: one slope for all 18 leagues was not rejected (p = 0.27), the
comeback test across 32 leagues gave p = 0.028, and LEC was picked because it was the
extreme. The README's What's next item 1 says the 2025 file is the out-of-sample test:
state the prediction, then run it. This file states it.

## What is known before the run

- **2026:** everything in ANALYSIS.md, and the output of this file's script on 2026,
  committed with it ([`results/lec-s18n/lec-2026-in-sample.json`](results/lec-s18n/lec-2026-in-sample.json)).
  It reproduces section 2's per-league tables exactly (the `comebacks` and `by_league`
  blocks equal those in `analysis-s18.json`), so the script measures what section 2
  measured. Its p-values on 2026 are in-sample: LEC was chosen there for being extreme, so
  they are not evidence and are not quoted as such.
- **2025:** the file (sha256 `882245414e94e13a9c70f14ed1047a36bffe2279f29526bffe884130d4aaf592`,
  downloaded 2026-12-14) has been read league-blind by S18h's drift run, S18i and S18i's
  post hoc run (team ids for Elo and clusters only). Known from them: 9,224 games in the
  season with 15-minute data, and 2025's 15-minute leads were about 20% narrower than 2026's
  (gold SD 2,560 against 3,130 in training). While writing this file, one more league-blind
  count was run with this script's loader: 9,224 games (as S18h), dated 2025-01-11 to
  2025-12-29, none without a league, 3,589 of them with a lead of 2,000+ at 15. **No number
  per league or team has been computed on 2025**, by this session or any earlier one.
- Claude (who wrote this) may have read public accounts of the 2025 LEC season during
  training; it has seen no statistics of this kind for it.
- **Ahmad's own prediction.** LEARNING.md (S18, "Do this by hand") asked Ahmad to write his
  own 2025 LEC prediction before anyone looked; it had not been written by 2026-12-21. This
  registration is Claude's, made in an unattended overnight session at the sprint
  coordinator's direction. Running it ends the blind version of that exercise for 2025;
  2027 is still unseen, so his own prediction can be made blind on 2027. The S18k
  registration says a league hypothesis "such as the LEC one in What's next item 1, is
  Ahmad's to register himself"; that sentence stays as registered, and this file departs
  from it, for 2025 only.

## Data, fixed now

- **File:** `data/raw/2025_LoL_esports_match_data_from_OraclesElixir.csv` with the sha256
  above. The script stops if the hash differs.
- **Games:** ANALYSIS.md's rows, read from the CSV instead of the database:
  `model.games_from_csv` (complete games, blue's view, all four 15-minute differences and a
  result), dated 2025-01-01 to 2025-12-31. Expected 9,224.
- **League:** each game's `league` value. **LEC** is the rows whose league is exactly `LEC`.
  International events (MSI, Worlds, EWC and the like) are their own leagues, as in 2026, so
  LEC teams' games there are not LEC games. "Others" is every other game in the season,
  whatever its league. If no game is `LEC`, the reading is **not testable**.
- **Team pairs** (for the cluster intervals only): as S18i, the two teams of a game whichever
  side each played (`calibration_s18i.pair` on `season_results`).

## The two predictions

**H1 (comebacks).** Among games where one team leads by 2,000+ gold at 15 (`|gold diff| ≥
2000`, as `analysis_s18.comebacks`), the trailing team wins **more often in LEC games than in
all other games**. Statistic: LEC's comeback rate minus the others' (pooled).

**H2 (flatter curve).** The slope of `logit P(blue wins) = a + b · gold diff at 15 / 1,000`
(blue's view, its own intercept, unpenalized, as `analysis_s18.by_league`) is **lower in LEC
games than in all other games pooled**. Statistic: `b(LEC) − b(others)`.

Both are directional: the direction is the one 2026 showed.

## The tests

- **Permutation tests, one-sided, in the predicted direction.** H1: LEC's label is shuffled
  over the 2k+ games (10,000 permutations, seed **18**); the statistic is LEC's count of
  comebacks, which, with LEC's number of games fixed, orders the permutations as the
  difference does. H2: LEC's label is shuffled over all of the season's games (10,000
  permutations, seed **19**), both slopes re-fitted each time. p = (1 + number of
  permutations at least as extreme) / 10,001.
- **Multiplicity: Holm** over the two p-values, family alpha **0.05** (the smaller p is judged
  at 0.025, the other at 0.05 if the first passes).
- **The opposite direction.** The same permutations give the opposite one-sided p. A
  hypothesis is **contradicted** when that p is at most **0.025** (unadjusted).
- **Team-pair cluster bootstrap, as a qualifier.** Games are not independent (the same teams
  meet several times), which a game-level permutation ignores. For each statistic, a 95%
  percentile interval from 2,000 resamples of team-pair clusters, drawn separately inside LEC
  and inside the others (seeds **20** for H1, **21** for H2). It doesn't change the reading;
  it decides one sentence of the write-up (below).

## What result means what, fixed now

Each hypothesis is **supported** (Holm rejects), **contradicted** (opposite p ≤ 0.025) or
neither. The overall reading:

| H1 and H2 | Reading |
|---|---|
| both supported | **replicates** |
| one supported, the other not contradicted | **partly replicates** (naming which) |
| one supported, the other contradicted | **mixed** |
| neither supported, at least one contradicted | **contradicted** |
| neither supported nor contradicted | **not shown** |
| no LEC games | **not testable** |

For each supported or contradicted hypothesis, the write-up says whether the cluster
interval lies wholly on that side of 0. If it doesn't, the write-up says "shown by the
game-level test, not by the cluster interval: it may rest on a few team pairs".

"Replicates" would mean LEC games in 2025 differed from the rest in the same direction as in
2026, which is what "LEC games swing more" predicts. It would not show why (style, meta,
format, the mix of teams), and it would not make LEC the extreme league. "Not shown" would
not mean LEC games are like the others; see the power below.

**Reported, not part of the reading:** LEC's rank among the eligible leagues on 2025 for each
measure (comebacks: leagues with 60+ games with a 2k+ lead; slope: leagues with 250+ games;
the same thresholds as 2026), with 1 / (number of eligible leagues) as the chance of ranking
first if the order were random; and section 2's two tests across leagues on 2025 (one slope
for all leagues with 250+ games, and the same comeback rate across leagues with 60+ such
games), with every league's numbers. These are the full `comebacks` and `by_league` outputs.

## Power, roughly

A normal approximation with 2026's counts (LEC 162 games with a 2k+ lead out of 4,702; LEC's
slope standard error 0.055 against 0.013 for the rest). If 2025 had 2026's LEC effect in full
(+0.085 in comeback rate, −0.142 in slope), the chance of each test passing at 0.025 one-sided
would be about 0.90 (H1) and 0.71 (H2). But 2026's LEC values were picked as the extremes of
32 and 18 leagues, so they overstate whatever true effect there is (the winner's curse). At
half the effect the chances drop to about 0.36 and 0.24. 2025 has fewer 2k+ games (3,589 of
9,224 against 4,702 of 9,786 in 2026), which lowers H1's power a little further. So "not
shown" is a likely outcome even if LEC games do swing a bit more.

## Limits, stated now

- The others are a mix of many leagues (41 in 2026) that differ among themselves (2026: p = 0.028 for
  comeback rates), so LEC differing from their pool is a weaker claim than LEC being unusual
  among leagues; the ranks are reported for that, without a test.
- The cluster bootstrap's team pairs share teams across pairs, so even its intervals are
  somewhat too narrow (as S18i said of the same clusters).
- 2025's leads were narrower than 2026's. Both tests compare LEC with the rest of the same
  season, so a shift that hit every league alike cancels; one that hit LEC differently does
  not, and can't be told apart from "LEC swings more".
- One league tested on one more season. 2027 can repeat it.

## Code and how it runs

[`scripts/lec_s18n.py`](../scripts/lec_s18n.py), with its tests
`tests/test_lec_script.py`, committed in the same commit as this file and the 2026 in-sample
output, before the run. It refuses a file whose sha256 is not the one above and refuses to
write over an existing output. After this commit is on GitHub and its CI is green, and at
least 300 s later (the order rule in [`preregistrations.md`](preregistrations.md#how-the-order-was-checked)),
it runs once from the repository root:

    uv run --no-sync python scripts/lec_s18n.py --year 2025 --json docs/results/lec-s18n/lec-2025.json

and the output is committed unedited before anything is written about it. If the run fails
before writing its output, the bug is fixed in its own commit, named here, and it runs again;
a run that writes its output is the registered result. Anything computed afterwards is
labelled post hoc.

Nothing here changes ANALYSIS.md's 2026 numbers or the S18k 2027 registration, which stays
league-blind.
