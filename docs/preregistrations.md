# Pre-registered tests

Every pre-registered measurement in this repository, on one page, with the missed
expectations left in. The details are in the [drift page](watching-for-drift.md) and
[`ANALYSIS.md`](../ANALYSIS.md) sections linked from each row; this page adds nothing new and
recomputes nothing.

**How to read this.** "Pre-registered" here means that the question, the method, the
statistics and either an expected result (S18b, S18c, S18f) or a rule that turns the result
into a verdict (S18h, S18i, S18k, S18n) were committed in a `docs/prereg-*.md` file before the
numbers they judge were computed. The order was checked from git, not taken from the text: for
each test, the commit that added the prereg against the first commit holding its results (git
committer times, from this PC's clock), and when each was on GitHub: the earlier of the first
GitHub Actions run whose head contains the commit and the first push event that contains it
(GitHub's clock; the events API misses some pushes, so this is an upper bound on the push).
S18n's push times are the repository activity API's.
The PC's clock ran about 76 to 85 s behind GitHub's on 2026-12-14/15 (measured against
api.github.com in the sprint's other repos that week; this repo's README doesn't measure it),
so gaps under 5 minutes are called **too close to call from timestamps**. A commit time is
only an upper bound on when results were seen: they were computed a few minutes before they
were committed. Git can show when a registration reached GitHub; it can't show when a data
file reached this PC, so "before any 2025 game was on this machine" rests on the README's word
and the file's recorded sha256. The analysis, the preregs and their readings were written by
Claude (an AI), as the README's "How this was built" says; nobody who watched these games
has checked the commentary. The numbers are copied from the README and its detail pages, `ANALYSIS.md` and the
files in [`results/`](results/).

Session ids (S18b ...) are the build log's; most also appear in the README's detail pages, `ANALYSIS.md` or the prereg files (S18c only in its file name).

## The tests

Dates are the registration commit's (UTC+7). "Order" is explained in the last section.

| # | Date | Question | Registered | Results first committed | Primary outcome as registered | Result | Registered verdict | Order |
|---|---|---|---|---|---|---|---|---|
| S18b | 2026-12-11 | [How much of a 15-minute gold lead's value is really "better teams get leads"?](../ANALYSIS.md#6-is-a-lead-really-just-the-better-team) | [prereg](prereg-s18b-team-strength.md), [`7297dc4`](https://github.com/Julminus/rift-analytics/commit/7297dc4) | [`4fd94eb`](https://github.com/Julminus/rift-analytics/commit/4fd94eb) | Relative change in gold's log-odds coefficient once pre-game Elo is added (bootstrap interval); held-out log loss with and without Elo. Expected: gold shrinks by 10% to 30%; Elo lowers log loss by less than 0.01 | Gold shrinks by 5.8% (bootstrap 4.9–6.8%), 0.546 to 0.514 per 1,000 gold, on 7,445 rated games; held-out log loss 0.5095 to 0.4964, a drop of 0.013 | No verdict rule. "As registered: gold's coefficient shrinks by 5.8% ... below the expected 10–30%"; Elo's gain "bigger than expected" | too close to call |
| S18c | 2026-12-11 | [Would re-training before each patch predict that patch better?](../ANALYSIS.md#5-can-a-model-call-the-game-at-15) | [prereg](prereg-s18c-staleness.md), [`0385680`](https://github.com/Julminus/rift-analytics/commit/0385680) | [`e7177d6`](https://github.com/Julminus/rift-analytics/commit/e7177d6) | Pooled per-game log loss, frozen minus re-trained, bootstrap 95% interval (seed 18). Expected: re-training helps by less than 0.005, interval including 0 | −0.0001 (−0.0004 to 0.0001) on the 2,312 test games: re-training 0.0001 worse; no patch differs by more than 0.0025 | No verdict rule. "Not in 2026 ... Re-training gained nothing" (expected "less than 0.005") | too close to call |
| S18f | 2026-12-13 | [Would the drift check stay quiet on 2026's held-out games and catch a model broken on purpose?](watching-for-drift.md#measured-on-2026) | [prereg](prereg-s18f-drift.md), [`12091fe`](https://github.com/Julminus/rift-analytics/commit/12091fe) | [`1f28147`](https://github.com/Julminus/rift-analytics/commit/1f28147) | Alert rule A/B/C on batches of 100+ games. Expected: no 2026 window with 100+ games alerts; 200 unchanged 300-game batches alert at most 5%; gold ×1.5 and ×2, results flipped 10% and 20%, blue's wins cut 20% alert at least 80% | No alert on any of the 9 windows with 100+ games. Unchanged batches 7.0% (14 of 200); gold ×1.5 75.5%, ×2 100%; flipped 10% 92.5%, 20% 100%; blue's wins cut 20% 100% | No verdict rule. "at most 5%: **missed**"; "×1.5 and ×2 at least 80%: **×1.5 missed**"; the flips and blue's wins "held" | shown |
| S18h-1 | 2026-12-14 | [Which drift rule, chosen on 2026 alone, meets the false-alarm and power targets v1 missed?](watching-for-drift.md#the-v2-rule) | [prereg](prereg-s18h-drift-2025.md), [`028ff32`](https://github.com/Julminus/rift-analytics/commit/028ff32) (targets, 16-rule grid, selection rule) | [`5ca2c34`](https://github.com/Julminus/rift-analytics/commit/5ca2c34) | Targets on 200 random batches: false alarms at most 5%, gold ×1.5 caught at least 80%. Of the 16 rules, among those meeting both on search patches 16.16–16.17, the smallest minimum batch (then fewer false alarms, more power, nearer v1); the pick run once on held-out 16.18–16.23 | v2 picked: v1's thresholds, judged only on 400+ games. False alarms 2.5% (search) / 1.0% (held out); gold ×1.5 caught 85.5% / 97.0% | "met" on both targets (held-out power: see Notes) | too close to call |
| S18h-2 | 2026-12-14 | [Does the 2026 model break on the 2025 season?](watching-for-drift.md#on-2025) | [`45e852f`](https://github.com/Julminus/rift-analytics/commit/45e852f) (v2 and the 2025 plan), final after two reviews [`8ceb4e2`](https://github.com/Julminus/rift-analytics/commit/8ceb4e2) | [`9fb2fae`](https://github.com/Julminus/rift-analytics/commit/9fb2fae) | v2 on the 2025 season and each month, read in order: season alerts through B or C = broke; else 2 or 3 judged months (by how many are judged) alerting through B or C = part of 2025 broke; else season alerts through PSI alone = the game moved, the model held; else not shown to break | 9,224 games, no alert: excess log loss −0.0295 (−0.0372 to −0.0220), calibration-in-the-large −0.0002 (−0.0084 to 0.0083), largest PSI 0.10; January to October all "ok" | "**Not shown to break**" | shown |
| S18i | 2026-12-14 | [Is the 2026 model under-confident on 2025, and is it the mix of teams?](watching-for-drift.md#on-2025) ([results page](results/calibration-s18i.md)) | [prereg](prereg-s18i-calibration-2025.md), [`054056f`](https://github.com/Julminus/rift-analytics/commit/054056f) | [`7283fea`](https://github.com/Julminus/rift-analytics/commit/7283fea) (first run); [`862401e`](https://github.com/Julminus/rift-analytics/commit/862401e) (re-run after a bug fix, the one reported) | Calibration slope `b` per season with a team-pair cluster bootstrap: interval wholly above 1 = under-confident. Then on rated games, the 2025 − 2026 gap without Elo (D0) and with it (D1): D1's interval above 0 and D1 ≥ D0 / 2 = the gap persists after team strength | 2025: 1.178 (1.122 to 1.226); 2026 held out: 0.960 (0.875 to 1.051); gap 0.217 (0.114 to 0.315). D0 = 0.184 (0.075 to 0.290), D1 = 0.160 (0.050 to 0.270) | "under-confident on 2025"; "more under-confident on 2025 than on 2026's held-out games"; "the gap persists after team strength": "not explained by the mix of teams, as Elo measures it" | too close to call (first run) |
| S18k | 2026-12-15 | [Does the model hold on the 2027 season, and does the lead-spread reading replicate?](watching-for-drift.md#2027) | [prereg](prereg-s18k-2027.md), [`6e1bbc9`](https://github.com/Julminus/rift-analytics/commit/6e1bbc9); registered version [`42bd219`](https://github.com/Julminus/rift-analytics/commit/42bd219) (tag `prereg-s18k-final`); 3 amendments, the first two each with a correction | none yet: the run is on the first download made on or after 2028-01-08 | Question 1: v2 drift verdict on the 2027 season by the S18h decision rule (k judged months by a fixed table). Question 2: `b_raw`, `b_std`, `c_eff` with a team-pair bootstrap (seed 27), read as replicates / partly / does not replicate / not tested | not run | not run | registered before any 2027 game exists |
| S18n | 2026-12-21 | [Do LEC games swing more? The 2026 hint, tested on 2025](../ANALYSIS.md#2-that-lead-means-less-in-this-league-does-it) ([results page](results/lec-s18n/README.md)) | [prereg](prereg-s18n-lec-2025.md), [`596aea5`](https://github.com/Julminus/rift-analytics/commit/596aea5) (with the script, its tests and its 2026 in-sample output) | [`38c4c68`](https://github.com/Julminus/rift-analytics/commit/38c4c68) | H1: LEC's comeback rate from 2k+ down at 15 above all other games'; H2: LEC's slope of win on gold at 15 below the others'. One-sided permutation tests (10,000, seeds 18 and 19), Holm at 0.05; contradicted if the opposite one-sided p ≤ 0.025; team-pair cluster intervals as a qualifier. Read as replicates / partly replicates / mixed / contradicted / not shown | 9,224 games. H1: 20.8% (20 of 96) against 11.7% (410 of 3,493), +0.091, p = 0.0085, cluster interval +0.014 to +0.183. H2: 0.463 against 0.629, −0.166, p = 0.0073, cluster interval −0.314 to +0.025 | "**replicates**"; H2 "shown by the game-level test, not by the cluster interval" | shown |

## Notes

Post hoc notes are given only where the README, its detail pages or `ANALYSIS.md` give them, and labelled as
they label them. Prereg files edited after their first commit: S18h (all before the 2025 run,
see below) and S18k (all before any 2027 game). The others were not edited after their first
commit.

- **S18b.** "Two post-hoc caveats (added after a review, not registered)": a logistic
  coefficient tends to grow whenever another predictor of the result joins, so on the
  probability scale the change is 9.0% (linear probability model 10.0%, no interval), and a
  noisy Elo likely makes 5.8–10% a lower bound. "Also post hoc": a gold × Elo interaction of
  0.011 per 100 points (−0.019 to 0.041). The sensitivity runs (K = 10, K = 30, a 20-game
  minimum: 5.2%, 6.1%, 5.7%) were registered. The prereg's "Games used" names the 9,786 games
  with 15-minute data and says the rated count is reported; it is 7,445.
- **S18c.** Limits the analysis states: the re-trained fit always contains all 7,474 frozen
  games, on 16.16 the two models are the same by construction, and "every earlier patch"
  includes some games played after a test patch began.
- **S18f.** "After the run (post hoc, not registered)": unchanged batches at other sizes
  alerted 13.5% at 100 games, 10% at 200, 7% at 300 and 2.5% at 600 or 1,000; two overlapping
  pairs of windows had a calibration interval just excluding 0. This post hoc sweep is what
  pointed S18h to bigger batches.
- **S18h.** Three commits changed the prereg after its first commit: `45e852f` (02:32:11)
  registered v2 and the 2025 plan, 44 s after the grid's results commit `5ca2c34`;
  `c37445e` (first review) and `8ceb4e2` (second review: the 2025 run as one tested script)
  completed it. All three precede the 2025 run by about 7 hours. The held-out patches
  16.18–16.23 were not fresh: S18f had judged most of them and its post hoc sweep had used
  them (the drift page says so). The held-out 97.0% "owes its gain to PSI" (drift page): excess log
  loss caught 80.5% there (with or without PSI), against 85.5% on the search batches. On 2025, post hoc: excess log loss is negative on the season and
  in every judged month, consistent with under-confidence, which rule B (one-sided) doesn't
  watch for; that led to S18i. Patch 15.17 alerted through PSI alone; patches are reported,
  not counted.
- **S18i.** A review after the first run found the bootstrap's team-pair clusters attached by
  position, not game id (about 4 of 2025's 10,044 games with a result and 8 of 2026's 9,966,
  by the review's count, took another game's pair). `425ff39` fixed it; the re-run
  (`862401e`) is reported, and only interval ends moved, by 0.002 or less. The results page:
  the prereg's bug clause "covers a run that fails; applying it to a silent bug found by
  review after the results were seen is an extension, disclosed here". "Post hoc, not
  registered": with each feature rescaled to the training spread the 2025 slope is 0.94 (0.90
  to 0.98) and the gap is no longer shown (−0.047, −0.150 to 0.051), committed separately in
  `3a48df6` ([`calibration-s18i-posthoc.json`](results/calibration-s18i-posthoc.json)).
- **S18k.** The rule and both margins of question 2 "were written after S18i's post hoc
  numbers were seen", which "is why 2025 can't count as a test of it and 2027 can" (the
  prereg says so). Versions on GitHub: `6e1bbc9` (first), `b128e4c` (after two reviews, tag
  `prereg-s18k`), `42bd219` (after a third, tag `prereg-s18k-final`, the registered text),
  `d6c1b93` (a bug fix, after the tag: it added the bullet that names it to the registered
  text's "What changed after the two reviews" section and reworded one registered paragraph in
  place; the prereg's "A note on `d6c1b93`" says so and keeps the tagged wording as the
  registered one). Appended after the tag: amendment 1 (`f321826`, a re-run can't replace an
  uncommitted result; the same commit added the note on `d6c1b93` and two edge cases left as
  registered) and its correction (`d96a07d`), amendment 2 (`c1bc940`, the output folder must
  be clean before every run) and its correction (`0f1912b`, which corrects a citation and
  states a limit, and changes no rule), and amendment 3 (`bdd08b2`: ignored files count as
  uncommitted, and a patch name holding anything but ASCII letters, digits, `.`, `_`, `-` or spaces
  is refused). Amendments 1 to 3 and the correction to amendment 1 each say that no rule,
  threshold, seed, batch or statistic changes.
- **S18n.** The prereg was edited only before its first commit. Before it was written, the
  2025 file had been read league-blind only (S18h, S18i and S18i's post hoc run), plus one
  league-blind count while writing it (9,224 games, 3,589 with a 2k+ lead), which the prereg
  states. It replaced an exercise LEARNING.md had left to the repository owner (his own blind
  2025 prediction) and departs from S18k's sentence that a league hypothesis is his to
  register; the prereg says both. The results page's post hoc notes (no LPL game in 2025's
  analysed set, the Americas leagues renamed) are labelled there.

## How the order was checked

For each registration commit: its committer time; when it was on GitHub (the earlier of its
first GitHub Actions run and its first push event, GitHub's clock, UTC); the first commit
holding the results it registers, and when that was on GitHub. **Gap A** = results commit
minus registration commit, both committer times on the PC's clock. **Gap B** = results commit
(committer time, PC clock) minus the registration's time on GitHub (GitHub's clock); the PC's
clock was behind, so the true gap B is probably about 80 s larger than shown (except S18n's,
when it was ahead; see below). In every row the
registration commit is an ancestor of the results commit on `main`, and each registration
commit is the head of its own CI run, so none reached GitHub in the same push as its results.
Reading: **shown** if both gaps are at least 300 s; **too close to call** if either is under
300 s but positive. Times are UTC+7 for commits, UTC for GitHub.

| Test | Registration commit (committer) | On GitHub by, UTC (push event or first CI run, whichever is earlier; run id) | Results commit (committer) | On GitHub by (same) | Gap A | Gap B | Reading |
|---|---|---|---|---|---|---|---|
| S18b | `7297dc4` 2026-12-11 21:42:55 | 14:44:23 (48805612997) | `4fd94eb` 21:45:31 | 14:47:00 (48806096077) | 156 s | 68 s | too close to call |
| S18c | `0385680` 2026-12-11 22:07:27 | 15:08:56 (48810203309) | `e7177d6` 22:09:39 | 15:11:08 (48810623468) | 132 s | 43 s | too close to call |
| S18f | `12091fe` 2026-12-13 23:21:29 | 16:22:58 (49133667999) | `1f28147` 23:28:30 | 16:29:59 (49134409210) | 421 s | 332 s | shown |
| S18h-1 | `028ff32` 2026-12-14 02:27:02 | 2026-12-13 19:28:31 (49153420651) | `5ca2c34` 02:31:27 | 19:32:56 (49153904826) | 265 s | 176 s | too close to call |
| S18h-2 | `45e852f` 2026-12-14 02:32:11 | 2026-12-13 19:33:40 (49153980734) | `9fb2fae` 09:32:09 | 2026-12-14 02:33:38 (49199252914) | 25,198 s | 25,109 s | shown |
| S18h-2, final | `8ceb4e2` 2026-12-14 02:47:20 | 2026-12-13 19:48:50 (49155570590) | `9fb2fae` 09:32:09 | as above | 24,289 s | 24,199 s | shown |
| S18i, first run | `054056f` 2026-12-14 09:53:18 | 02:54:49 (49201644076) | `7283fea` 09:56:06 | 02:57:34 (49201961508) | 168 s | 77 s | too close to call |
| S18i, re-run | `054056f` | as above | `862401e` 09:59:56 | 03:01:25 (49202398445) | 398 s | 307 s | shown |
| S18k | `6e1bbc9` 2026-12-15 02:49:55 | 2026-12-14 19:51:25 (push; run 49377633655 at 19:51:26) | none | – | – | – | before 2027 |
| S18k, registered version | `42bd219` 2026-12-15 03:08:15 | 2026-12-14 20:09:49 (push; run 49381375458 at 20:09:50) | none | – | – | – | before 2027 |
| S18n | `596aea5` 2026-12-21 05:12:20 | 2026-12-20 22:12:24 (push; run 50686940212 at 22:12:26) | `38c4c68` 05:22:05 | 22:22:07 (push; run 50687991639 at 22:22:09) | 585 s | 581 s | shown |

**Where the order can't be shown from timestamps.**

- **S18b, S18c, S18h-1 and S18i's first run.** Their results were committed 2 min 12 s to
  4 min 25 s after the registration by the PC's clock, and 43 s to 2 min 56 s after GitHub had
  the registration by mixed clocks (gap B), within or near the clock's error. The README's detail
  pages (for S18b and S18c: "each with its method committed in `docs/prereg-*.md` before it ran";
  for S18h-1: the targets, grid and selection rule "were committed before the search") and the
  S18i results page ("committed ... before any number was computed") say the registration came first, and
  each registration reached GitHub in its own push before its results'. But the computation
  itself isn't timestamped, so these four rest on the session's word, not on timestamps.
- **S18i's re-run** (the reported output) came 6 min 38 s after the registration commit, but
  it is the second run of the same registered method; the first run's results were seen
  before it.
- **S18n**: the PC's clock was about 14 to 20 s *ahead* of GitHub's that night (measured
  against api.github.com), so its true gap B is about 565 s, still over 300 s. Its push times
  are from the repository activity API (`repos/.../activity`), because the events API had
  not listed those pushes 40 to 50 minutes after them (checked 23:04 UTC; still none at
  23:20). The run itself started at 22:21:41 UTC by the PC's clock, after the
  registration's CI run had finished green; the output holds no timestamp, so that start
  time is the session's own record (the run takes about 20 s, consistent with the results
  commit at 22:22:05).
- **S18h-2 and S18k** are the strongest: the 2025 run came about 7 hours after its final
  registration was on GitHub, and S18k was on GitHub (the four registration versions' CI runs all green) before any
  2027 game had been played. S18h-2 rests on one claim git can't check: that the 2025 file
  wasn't on this PC before the run (the drift page says it "could not be downloaded" until then; the S18h prereg says Google
  Drive refused the download).
