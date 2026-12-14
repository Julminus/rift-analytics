# The 2026 model on the 2025 season (S18h)

On the 2025 season (9,224 games), the 2026 win model is **not shown to break** under the
registered v2 rule. The season batch raised no alert: excess log loss −0.0295 (95% interval
−0.0372 to −0.0220), calibration-in-the-large −0.0002 (−0.0084 to 0.0083), and the largest
feature PSI 0.10 (`xp_diff_15`), against alert lines of +0.02, ±0.05 and 0.25. All 10 judged
months (January to October) came out "ok", so none counts toward the k = 3 needed for "part
of 2025 broke"; November (94 games) and December (131) were too few to judge. Of the 11
patches with 400+ games, one, 15.17, alerted through PSI alone; patches are reported, not
counted.

## How it was run

As registered in [`../../prereg-s18h-drift-2025.md`](../../prereg-s18h-drift-2025.md) (parts
2 and 3), before any 2025 game was on this machine. `scripts/drift_2025.sh`, unchanged from
commit `8ceb4e2`, ran `rift-analytics drift --rule v2 --model models/oe2026/win15.joblib` on
the 2025 Oracle's Elixir file as downloaded, read with the 2026 file. The model's sha256
matched the registered one (`c599b9d7…`). The reader parsed the 2025 file as it was; no code
changed between the registration and the run. Every other file in this folder is the
script's output, committed unedited at `9fb2fae` (the pre-commit hook normalised line endings
only): one JSON report per batch, and each batch's exit code in `exit-codes.txt` (0 ok, 3
alert, 4 too few games). No batch exited 1.

- **Input file:** `2025_LoL_esports_match_data_from_OraclesElixir.csv`, sha256
  `882245414e94e13a9c70f14ed1047a36bffe2279f29526bffe884130d4aaf592`, 79,186,324 bytes,
  downloaded 2026-12-14 05:17 (UTC+7). Oracle's Elixir republishes its files, so a fresh
  download may differ.
- **Games:** the 9,224 are the 2025 games with complete data and a patch, filtered the same
  way as training (`model.games_from_csv`).
- **Order, checked outside this machine:** GitHub created the CI run for the registration
  commit `8ceb4e2` at 2026-12-13T19:48:50Z, before the 2025 file existed here (05:17 UTC+7
  is 22:17Z).

## The verdict, step by step (part 3's order)

1. **Season through B or C?** No. The season raised no alert at all. Not "broke".
2. **At least k judged months through B or C?** m = 10 judged months (January to October;
   November and December are "too few games"), so k = 3. 0 months alerted, through anything.
   Not "part of 2025 broke".
3. **Season through A only?** No: its largest PSI is 0.10. Not "the game moved".
4. So: **not shown to break.**

Post hoc, not registered (added after S18i): a largest PSI of 0.10 does not mean the
features held still. 2025's 15-minute differences were about 20% narrower than the training
games' (standard deviation of the gold difference 2,560 against 3,130; XP 1,935 against
2,565; [`../calibration-s18i-posthoc.json`](../calibration-s18i-posthoc.json)). PSI cuts at
the training deciles, so an even squeeze toward 0 moves only part of the mass between bins,
and gold's PSI was 0.05. Read against S18i's calibration slope, that squeeze matters more than
the PSI says ([`../calibration-s18i.md`](../calibration-s18i.md)).

Part 2 also expected months and patches to alert about as often as 2026's unchanged batches.
Months: 0 of 10. Patches with 400+ games: 1 of 11 (15.17, through A only). On 2026's 400
unchanged batches A never fired (the search's 5 alerts were all B, the held-out 2 both C), so
15.17 is more likely a real shift in a feature than a false alarm.

## The season

| 2025 season, 9,224 games | Value (95% interval) | Reference: the 7,474 training games |
|---|---|---|
| Excess log loss (B: alert at ≥ 0.02, interval above 0) | −0.0295 (−0.0372 to −0.0220) | −0.0002 |
| Calibration-in-the-large (C: alert at ≥ 0.05 from 0, interval excluding 0) | −0.0002 (−0.0084 to 0.0083) | 0.0 |
| Largest feature PSI (A: alert at ≥ 0.25) | 0.10 (`xp_diff_15`; gold 0.05, CS 0.07, kills 0.02) | |
| Log loss | 0.516 (0.508 to 0.525) | 0.496 |
| Brier score | 0.173 (0.170 to 0.177) | 0.165 |
| ROC AUC | 0.820 (0.812 to 0.828) | 0.835 |
| Blue win rate | 53.3% | |

## Months

A month is judged when it has 400+ games and ran. Reasons listed for a month under 400 games
don't count.

| Month | Games | Verdict | Excess log loss (95% interval) | Calibration-in-the-large (95% interval) | Largest PSI |
|---|---|---|---|---|---|
| January | 464 | ok | −0.0275 (−0.0589 to 0.0081) | 0.0115 (−0.0258 to 0.0468) | 0.10 xp |
| February | 976 | ok | −0.0353 (−0.0576 to −0.0120) | 0.0163 (−0.0098 to 0.0410) | 0.11 xp |
| March | 645 | ok | −0.0191 (−0.0506 to 0.0143) | −0.0138 (−0.0439 to 0.0185) | 0.09 xp |
| April | 1,478 | ok | −0.0411 (−0.0590 to −0.0222) | 0.0030 (−0.0176 to 0.0229) | 0.06 xp |
| May | 1,493 | ok | −0.0329 (−0.0505 to −0.0119) | 0.0019 (−0.0180 to 0.0237) | 0.11 xp |
| June | 668 | ok | −0.0128 (−0.0429 to 0.0202) | −0.0050 (−0.0385 to 0.0262) | 0.14 CS |
| July | 817 | ok | −0.0339 (−0.0608 to −0.0071) | −0.0120 (−0.0407 to 0.0171) | 0.09 xp |
| August | 1,196 | ok | −0.0312 (−0.0509 to −0.0096) | −0.0072 (−0.0324 to 0.0170) | 0.21 xp |
| September | 750 | ok | −0.0289 (−0.0519 to −0.0010) | 0.0123 (−0.0186 to 0.0413) | 0.17 xp |
| October | 512 | ok | −0.0203 (−0.0522 to 0.0169) | −0.0038 (−0.0397 to 0.0323) | 0.18 CS |
| November | 94 | too few games | 0.0393 (−0.0578 to 0.1429) | 0.0385 (−0.0545 to 0.1282) | 0.30 CS (A listed) |
| December | 131 | too few games | −0.0090 (−0.0679 to 0.0589) | −0.0784 (−0.1558 to −0.0090) | 0.26 xp (A and C listed) |

## Patches (reported, not counted)

Patches overlap the months, so the registration reports them and doesn't count them. 11 of
the 24 patches had 400+ games; one alerted, 15.17, through A only (`xp_diff_15` PSI 0.263),
with B and C quiet. The small patches at the end of the year (15.20 to 15.24, 19 to 192
games) list PSIs up to 0.998 and, for 15.24, a C reason. They are under 400 games and not
judged. They are also larger than what 2026's small batches showed at these sizes: there,
PSIs over 0.25 appeared only at 32 games or fewer (16.22, 16.23, December), and November's
109 games peaked at 0.13. In 2025, 15.20 has 0.28 on 192 games, 15.21 0.72 on 60 and 15.24
0.96 on 75. That may be a real end-of-year shift; it is not tested.

| Patch | Games | Verdict | Excess log loss (95% interval) | Calibration-in-the-large (95% interval) | Largest PSI |
|---|---|---|---|---|---|
| 15.01 | 272 | too few games | −0.0371 (−0.0795 to 0.0093) | 0.0103 (−0.0385 to 0.0564) | 0.15 xp |
| 15.02 | 491 | ok | −0.0176 (−0.0491 to 0.0158) | 0.0066 (−0.0283 to 0.0427) | 0.11 xp |
| 15.03 | 569 | ok | −0.0304 (−0.0584 to 0.0020) | 0.0335 (−0.0004 to 0.0679) | 0.10 xp |
| 15.04 | 329 | too few games | −0.0468 (−0.0885 to −0.0012) | −0.0118 (−0.0547 to 0.0312) | 0.13 xp |
| 15.05 | 214 | too few games | 0.0311 (−0.0300 to 0.0973) | −0.0157 (−0.0761 to 0.0435) | 0.16 xp |
| 15.06 | 404 | ok | −0.0619 (−0.0921 to −0.0304) | −0.0054 (−0.0413 to 0.0347) | 0.07 xp |
| 15.07 | 738 | ok | −0.0435 (−0.0691 to −0.0172) | −0.0044 (−0.0377 to 0.0228) | 0.05 xp |
| 15.08 | 720 | ok | −0.0332 (−0.0606 to −0.0059) | 0.0179 (−0.0136 to 0.0489) | 0.08 xp |
| 15.09 | 774 | ok | −0.0356 (−0.0610 to −0.0105) | −0.0065 (−0.0337 to 0.0220) | 0.11 xp |
| 15.10 | 637 | ok | −0.0228 (−0.0526 to 0.0075) | 0.0066 (−0.0260 to 0.0419) | 0.13 xp |
| 15.11 | 389 | too few games | −0.0186 (−0.0547 to 0.0205) | −0.0179 (−0.0603 to 0.0269) | 0.17 CS |
| 15.12 | 166 | too few games | −0.0158 (−0.0797 to 0.0519) | −0.0045 (−0.0679 to 0.0574) | 0.20 xp |
| 15.13 | 385 | too few games | −0.0431 (−0.0795 to −0.0023) | −0.0062 (−0.0469 to 0.0348) | 0.13 xp |
| 15.14 | 515 | ok | −0.0304 (−0.0623 to 0.0033) | −0.0191 (−0.0534 to 0.0178) | 0.08 xp |
| 15.15 | 556 | ok | −0.0266 (−0.0554 to 0.0052) | −0.0097 (−0.0444 to 0.0263) | 0.22 xp |
| 15.16 | 551 | ok | −0.0288 (−0.0600 to −0.0006) | 0.0023 (−0.0355 to 0.0364) | 0.21 xp |
| **15.17** | 552 | **alert (A)** | −0.0205 (−0.0538 to 0.0149) | 0.0051 (−0.0303 to 0.0428) | **0.26 xp** |
| 15.18 | 182 | too few games | −0.0553 (−0.0963 to −0.0073) | −0.0081 (−0.0670 to 0.0524) | 0.14 CS |
| 15.19 | 378 | too few games | −0.0202 (−0.0619 to 0.0263) | 0.0328 (−0.0121 to 0.0733) | 0.16 CS |
| 15.20 | 192 | too few games | −0.0296 (−0.0753 to 0.0219) | −0.0484 (−0.1095 to 0.0150) | 0.28 xp (A listed) |
| 15.21 | 60 | too few games | 0.0756 (−0.0468 to 0.2206) | 0.0542 (−0.0601 to 0.1704) | 0.72 kills (A listed) |
| 15.22 | 19 | too few games | −0.0238 (−0.1515 to 0.1263) | 0.0262 (−0.1631 to 0.2221) | 0.998 CS (A listed, all four features) |
| 15.23 | 56 | too few games | −0.0314 (−0.1165 to 0.0628) | −0.0531 (−0.1528 to 0.0477) | 0.34 CS (A listed) |
| 15.24 | 75 | too few games | 0.0077 (−0.0733 to 0.1028) | −0.0974 (−0.1966 to −0.0021) | 0.96 xp (A and C listed) |

"xp", "CS" and "kills" are `xp_diff_15`, `cs_diff_15` and `kill_diff_15`.

## Post hoc: not registered

Everything below was noticed after the run. None of it changes the verdict above.

**Consistent with under-confidence on 2025.** Excess log loss is negative on the season
(−0.0295, −0.0372 to −0.0220) and in every judged month, from −0.0128 (June) to −0.0411
(April). In six of the ten (February, April, May, July, August, September) the whole
interval is below 0. All 11 patches with 400+ games are negative too, five of them with the
whole interval below 0. Negative excess is a calibration error, not "better than expected":
the log loss is lower than the model's own probabilities predict, so the games went the way
it leaned more often than it said. That is consistent with under-confidence (probabilities
too close to 50%); the calibration slope, which would show it directly, was not measured.
(Measured since, by a follow-up registered before it ran: 1.18, 1.12 to 1.23, and not
explained by team strength as Elo measures it; [`../calibration-s18i.md`](../calibration-s18i.md).)

- A shift in the base rate is ruled out: calibration-in-the-large is about 0 (−0.0002), and
  blue won 53.3% of 2025's games against 53.9% of 2026's held-out ones.
- A different mix of games could produce the same pattern: for instance more mismatched
  teams, where strength drives both the lead at 15 and the result. That is not tested.
- On 2026's held-out games the same number was indistinguishable from 0 (+0.0102, −0.0093 to
  0.0297; [`../drift-s18f.json`](../drift-s18f.json), `windows.all_held_out`); 2025's is
  clearly below 0.
- Rule B alerts only on excess of +0.02 or more (a model doing worse than it expects). It is
  one-sided by design, so it doesn't watch for this, and the registration says nothing about
  what it would mean.
- The bootstrap treats games as independent. They cluster by team, series and league, so
  every interval here is somewhat too narrow. That doesn't threaten the verdict (B's upper
  bound on the season, −0.022, is far from +0.02), but it weakens "six of ten months wholly
  below 0" as independent evidence; the months are parts of one season.

**Log loss and AUC: not distinguishable from 2026's held-out games.** On 2025 log loss is
0.516 and ROC AUC 0.820. Against 2026's 2,312 held-out games (0.503 and 0.830; the main
README's Results table and [`../model-s18.json`](../model-s18.json)) that is 0.013 higher log
loss and 0.010 lower AUC, and both 2025 values lie inside 2026's held-out 95% intervals (log
loss 0.482 to 0.522, AUC 0.815 to 0.846; `drift-s18f.json`, `windows.all_held_out`): not
distinguishable. The comparison with the training games (0.496 and 0.835) is in-sample, so
it says little. And the two seasons' games differ: the log loss the model expects from its
own probabilities is about 0.546 on 2025 (0.516 + 0.0295) and about 0.493 on 2026's
held-out games (0.503 − 0.0102). Raw log loss and AUC across seasons measure the games as
much as the model.

**2025 is the season before the model's, not after it.** As part 2 of the registration says,
this tests whether the 2026 model carries to another season. It is not a test of the next
one; 2027's games are.

**`xp_diff_15` moved in the second half of the year.** Its PSI is 0.06 to 0.11 in January to
July, 0.17 to 0.21 in August and September and 0.14 in October, and 0.21 to 0.26 on patches
15.15 to 15.17. Only 15.17 crossed 0.25. B and C stayed quiet throughout.
