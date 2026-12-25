# Watching for drift

Moved from the [README](../README.md#watching-for-drift), which has the short version.

## The check and its alert rule

The model is trained once. A new season (a new map, new objectives, a different gold
economy) is where it could break, so `rift-analytics drift` (or `make drift`) checks it on
games it wasn't trained on:

```bash
uv run rift-analytics drift --model models/win15.joblib --patch 14.10   # exit 0 ok, 3 alert, 4 too few games
uv run rift-analytics drift --rule v2 --since 2026-08-01 --csv data/raw/2026_LoL_esports_match_data_from_OraclesElixir.csv
```

On the quickstart's synthetic file (`fixture`, default seed 13), `make drift` raises an alert (exit 3)
although the generator is the same for every patch: a false alarm, of the kind whose rate is
measured below; with `--seed 14` it reports ok. Read an alert on synthetic data as a demo of the
output, not as drift.

The batch is every game outside the model's training patches (named in the `win15.json`
beside it), narrowed by `--patch`, `--since` and `--until`; `--csv` reads files instead of the
database, and the training season must be among them. It prints a JSON report:

- **feature drift:** each feature's population stability index (PSI) against the training
  patches, in 10 bins cut at their deciles;
- **performance:** log loss, Brier score, ROC AUC, calibration-in-the-large (observed blue
  win rate minus mean prediction) and excess log loss (the log loss minus the log loss the
  model expects from its own predictions, so a batch of closer games isn't mistaken for a
  worse model), each with a 95% bootstrap interval over games.

The alert rule was committed before the check ran on anything real
([`docs/prereg-s18f-drift.md`](prereg-s18f-drift.md)). On a batch of 100 or more games it
alerts when any feature's PSI is 0.25 or more, when excess log loss is 0.02 or more with its
interval above 0, or when calibration-in-the-large is 0.05 or more from 0 with its interval
excluding 0. A smaller batch gets "too few games" (exit 4). Games without a patch are left
out, as in training.

## Measured on 2026

Measured on 2026 ([`docs/results/drift-s18f.json`](results/drift-s18f.json), from the
raw CSV): the shipped model, trained on 16.01–16.15, raised **no alert** on any held-out
patch with 100+ games (16.16, 16.17, 16.18, 16.20: 320 to 782 games), any month (August to
November: 109 to 1,128) or all 2,312 games together, as expected, since re-training gained
nothing there. 16.22 (32 games), 16.23 (19) and December (9) were too few to judge; three or
all four of their features had a PSI over 0.25, which is what a handful of games does to a
10-bin PSI. To test the rule's
power, 200 random 300-game batches of the held-out games were checked as drawn and broken
on purpose:

| The same 200 batches | Alerted | Expected (pre-registered) |
|---|---|---|
| Unchanged (false alarms) | 7.0% | at most 5%: **missed** |
| Gold difference ×1.25 / ×1.5 / ×2 | 28.5% / 75.5% / 100% | ×1.5 and ×2 at least 80%: **×1.5 missed** |
| Results flipped in 5% / 10% / 20% of games | 50% / 92.5% / 100% | 10% and 20% at least 80%: held |
| Blue's wins turned to losses, 10% / 20% of them | 93% / 100% | 20% at least 80%: held |

Two expectations failed: the false-alarm rate is above 5%, and a 50% gold inflation is caught
three times in four, not four in five. Neither miss is far outside chance (14 of 200 would
happen about one time in eight if the true rate were 5%), and "nothing wrong" is relative:
the batches come from patches where re-training gained nothing, but the pool they are drawn
from has an excess log loss of 0.010 itself (−0.009 to 0.030, so not distinguishable from 0),
half the alert line, so some of those 7% may be real, small drift. After the run (post hoc, not registered), unchanged batches drawn the
same way (seed 18) at other sizes alerted 13.5% of the time at 100 games, 10% at 200, 7% at
300 and 2.5% at 600 or 1,000 (two batches share games, about 13% of them at 300 and 43% at
1,000, so these are not 200 independent tries). Read an alert on a few hundred games as "look closer" and judge a season on 600 or
more. Also post hoc: two overlapping pairs of windows had a calibration-in-the-large
interval just excluding 0 (16.16 and August, which share most of their games, +3.3 and +3.4
points; 16.17 and September −3.5 and −3.6); the 0.05 floor is what kept them from alerting. The breaks are synthetic, and the check needs results, so it
can only run after a batch of games has been played.

## The v2 rule

**A v2 rule, fixed before 2025 exists here.** Because v1 missed two of its own targets, a v2
was chosen on 2026 alone while the 2025 file still could not be downloaded
([`docs/prereg-s18h-drift-2025.md`](prereg-s18h-drift-2025.md): the targets, a 16-rule
grid and the selection rule were committed before the search; the chosen rule and its 2025
plan before any 2025 game). The grid searched batches of patches 16.16–16.17 only; 16.18–16.23
(910 games) were kept for one check of the chosen rule, though S18f had already judged most
of them and its post-hoc sweep, which pointed to bigger batches, had used them
([`docs/results/drift-s18h.json`](results/drift-s18h.json),
`scripts/drift_s18h.py`). The grid's pick, **v2, keeps v1's thresholds and judges only
batches of 400 or more games** (`rift-analytics drift --rule v2`; v1 stays the default and
reproduces S18f's file byte for byte):

| 200 batches of 400 games | Search (16.16–16.17) | Held out (16.18–16.23) | Target |
|---|---|---|---|
| Unchanged (false alarms) | 2.5% | 1.0% | at most 5%: met |
| Gold difference ×1.5 | 85.5% | 97.0% | at least 80%: met |
| Gold ×1.25 / results flipped 5% | 40.5% / 61.5% | 23.5% / 61.5% | reported |

Neither a 97.5% (Bonferroni) interval nor a 0.03 excess threshold helped: the first pushed power
below 80% at 300 and 400 games, and the second changed no batch at all: in these batches, an
excess whose interval cleared 0 on 300+ games was already above 0.03. The power target is met
with no room to spare on the search games (171 of 200; Wilson interval 80.0% to 89.7% if the
batches were independent, which they aren't: a batch is 29% of the search games and 44% of
the held-out ones). The held-out 97% owes its gain to PSI: excess log loss caught 80.5% there
(with or without PSI) and PSI 76.5%, against 85.5% and 1% on the search batches. v2 also gives up something: a batch
of 100 to 399 games, which v1 judged, can no longer alert. On 2025 the registered reading, in this order: the whole season alerting
through excess log loss or calibration means the model broke; otherwise 2 or 3 months
alerting that way (by how many are judged) mean part of 2025 broke; otherwise the season
alerting through PSI alone means the game moved but the model held; otherwise, not shown to
break. `scripts/drift_2025.sh` runs all of it (part 3 of the registration, added after two
reviews and still before any 2025 game).

## On 2025

**On 2025: not shown to break.** The script ran once, as committed, on the 2025 file
([`docs/results/drift-2025/`](results/drift-2025/README.md), raw output unedited). The
season's 9,224 games raised no alert: excess log loss −0.0295 (−0.0372 to −0.0220),
calibration-in-the-large −0.0002 (−0.0084 to 0.0083), largest PSI 0.10 (`xp_diff_15`).
January to October, the 10 months with 400+ games, were all "ok" (3 were needed for "part of
2025 broke"); November and December were too few. Of the 11 patches with 400+ games, 15.17
alerted through PSI alone (0.263); patches are reported, not counted. Post hoc: excess log
loss is negative on the season and in every judged month, six of them with the whole
interval below 0. Negative excess is a calibration error, not "better than expected": it is
consistent with under-confidence (probabilities too close to 50%), and B, which is
one-sided, doesn't watch for it. A shift in the base rate is ruled out (calibration-in-the-large
about 0). A follow-up registered before it ran (S18i,
[`docs/results/calibration-s18i.md`](results/calibration-s18i.md); the commits are
[too close for timestamps to show that order](preregistrations.md#how-the-order-was-checked)) measured the
calibration slope: 1.18 (1.12 to 1.23) on 2025 against 0.96 (0.88 to 1.05) on 2026's held-out
games. By its registered rule the model is under-confident on 2025, and on rated games the
gap between seasons (0.18) persists after a pre-game Elo term (0.16, interval above 0), so the
mix of teams, as Elo measures it, doesn't explain it. Post hoc, not registered: 2025's
15-minute leads were about 20% smaller (gold difference SD 2,560 against 3,130 on the training
games) and meant about as much, slightly less: with each feature rescaled to the training
spread the slope is 0.94 (0.90 to 0.98). That is consistent with 2025's leads being narrower
for reasons this can't identify (pace, economy, meta, or a different mix of games in the
file), not with a model that is timid in general; "under-confident" describes the result, it
doesn't explain it. Log loss 0.516 and ROC AUC 0.820 are 0.013 higher and
0.010 lower than on 2026's held-out games (0.503, 0.830), inside those games' 95% intervals:
not distinguishable. The comparison with the training games (0.496, 0.835) is in-sample, and
the two seasons' games differ (the log loss the model expects from its own probabilities is
0.546 on 2025, 0.493 on 2026's held-out games). 2025 is the season before the model's, so
2027 is still the forward test.

## 2027

**2027, registered before it exists.** The forward test is written down while Oracle's
Elixir has no 2027 file ([`docs/prereg-s18k-2027.md`](prereg-s18k-2027.md), S18k, git
tag `prereg-s18k-final`): the model and the 2026 file by sha256, and one run on the first download
made on or after 2028-01-08. It repeats S18h's v2 drift run on the 2027 season, each month
and each patch, read by the same decision rule, and measures the calibration slope two ways:
with the features as they come, and with each feature rescaled from 2027's spread to the
training games' (S18i's post hoc rescale, now registered, with team-pair cluster intervals).
The lead-spread reading "replicates" only if the spread of the model's predictions moved by
5% or more, the slope moved with it (its interval wholly on the side the spread predicts),
and the rescaled slope's interval sits inside 0.85 to 1.15; a spread that moves while the
slope stays near 1 reads "does not replicate", and so does a slope that departs while the
spread stays put. If the drift verdict is "broke" or "part of
2027 broke", the model is re-trained on 2027 by a procedure fixed in the same file, and the
README says so. `scripts/forward_2027.py` runs it in two steps: `--record` hashes the 2027
file into `input.json`, which is committed and pushed, and then the analysis, which refuses
to run before that date, before `input.json` is committed, on any other file, or while
anything in its output folder isn't committed, ignored files included, or on a 2027 patch name that isn't a plain file name (amendments 1 to 3, appended to the registration after the tag). Its tests
run it on a synthetic stand-in. Until then, the drift command above is not run on 2027 games. What GitHub shows: the first version (`6e1bbc9`) was on GitHub by
2026-12-14T19:51:26Z (CI run 49377633655), the revision after two independent reviews
(`b128e4c`, tag `prereg-s18k`) by 20:02:58Z (49379966904), the registered version after a
third (`42bd219`, tag `prereg-s18k-final`) by 20:09:50Z (49381375458), and one bug fix found
by a fourth (`d6c1b93`, named in the registration) by 20:16:30Z (49382753853); every run
green, two weeks before any 2027 game could be played.
