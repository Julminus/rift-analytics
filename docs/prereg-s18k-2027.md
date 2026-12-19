# The 2027 forward test, registered before any 2027 game exists (2026-12-15)

The 2026 win model has been tested on games it wasn't trained on twice, both times looking
back: on 2026's later patches (S18f, S18h) and on 2025, the season before its own (S18h's
drift run, "not shown to break"; S18i's calibration slope, 1.18 on 2025). The forward test is
2027, the season after the model's. Oracle's Elixir has no 2027 file yet, so no 2027 game can
have been seen by anyone, me included. This file fixes, before that changes, what will be
computed on 2027, what each result will mean, and what happens if the model breaks.

The first version (`6e1bbc9`) was revised the same night after two independent reviews,
still before any 2027 game exists; what changed and why is at the end. The registration is
the version at the git tag **`prereg-s18k-final`** (an earlier tag, `prereg-s18k`, marks the
first revision, `b128e4c`, before a third review's fixes). From 2027-01-01 on, any change is an
amendment, labelled with its date and reason, and anything decided after the run is labelled
post hoc.

Two questions, from the README's What's next (items 2 and 3):

1. **Does the 2026 model hold on 2027?** The drift check, with S18h's v2 rule, on the season
   and on each month, read by S18h's decision rule.
2. **Does the lead-spread reading replicate?** On 2025, after S18i's registered result was
   seen, the model's slope above 1 matched 2025's narrower 15-minute leads: with each
   feature rescaled to the training spread, 2025's slope went from 1.18 to 0.94 and the gap
   to 2026 was no longer shown. That was found on 2025, so it was only a description there.
   Here it becomes a registered test on a season nobody has seen.

Nothing is computed or reported per league, region or team. Team ids are used only for the
bootstrap clusters. (A league hypothesis, such as the LEC one in What's next item 1, is
Ahmad's to register himself.)

## Model, data and when the run happens

- **Model:** `models/oe2026/win15.joblib`, the logistic regression on four features at 15
  minutes trained on 2026 patches 16.01–16.15, sha256
  `c599b9d7e6126a126f9b025f6c78529510c98e1054ceadfcd32fcb20dd736446`, with its metadata
  `models/oe2026/win15.json` (which lists the training patches), sha256
  `16097d90676c184956483586bf4d38b0ed21bee5bbf254be2e98694a2eb2368b`. Neither is in git; both
  must be kept until the run.
- **The training season:** `data/raw/2026_LoL_esports_match_data_from_OraclesElixir.csv`,
  this machine's copy, sha256
  `37833c6e53d612220c52b48a7ef27ad92e8cc11bf74478850cd7daad4d5d2d3a` (the file S18f, S18h and
  S18i read). Not a fresh download: Oracle's Elixir republishes its files. It must still read
  as 7,474 training games and 2,312 held-out games, or the script refuses. The drift check
  needs the training games as its reference; the standardisation needs their spread.
- **2027:** `data/raw/2027_LoL_esports_match_data_from_OraclesElixir.csv`, Oracle's Elixir's
  yearly file under its usual name (`<year>_LoL_esports_match_data_from_OraclesElixir.csv`),
  unedited. `rift-analytics fetch` doesn't know the 2027 file's Drive id yet; downloading it
  by hand into `data/raw` under that name is the same file. Read with the 2026 file, as S18h
  read 2025 (`model.games_from_csv([2027 file, 2026 file])`). Games without a patch are left
  out, as in training. The 2027 season is the games dated 2027-01-01 up to 2028-01-01.
- **When:** once, on the first download of the 2027 file made on or after **2028-01-08**, a
  week into 2028 so the season's last games are in it. The script refuses to run before
  that date (by the clock; the file's modification time is recorded, but a download tool
  may set it, so it isn't checked).

## The run: two steps, with a commit between them

[`scripts/forward_2027.py`](../scripts/forward_2027.py), from the repository root:

1. `uv run --locked python scripts/forward_2027.py --record` hashes the 2027 file and writes
   its sha256, size, modification time and the time of recording to
   `docs/results/forward-2027/input.json`. It computes nothing else and reads no row.
2. `input.json` is committed and pushed on its own. GitHub's record of that push dates the
   file before any result exists.
3. `uv run --locked python scripts/forward_2027.py` runs the analysis. It refuses unless
   `input.json` is committed exactly as it is (the script checks the commit; the push is
   the person's step), and the 2027 file's sha256 matches it. So
   the analysis runs on the recorded file only, and swapping in another download means a
   new `input.json` commit, visible in git.

The analysis also refuses if: the date (UTC) is before 2028-01-08; the model, its metadata
or the 2026 file is missing or has another sha256; the git tag `prereg-s18k-final` is missing;
more than 1% of the 2027 file's complete games are dated outside 2027 (another season's
file); the file holds fewer than 5,000 complete 2027 games, or the 2027 season batch (complete
games with a patch outside the training patches, dated in 2027) has fewer than
5,000 games (2025 had 9,224; a reader that drops the games, say after a change of date
format, would otherwise run on nothing); the 2026 file, read alone, no longer gives
7,474 training + 2,312 held-out games; or git is missing. Up to 1% of games dated outside 2027
(a game near midnight, a stray from 2028) are left out, as the date filters do anyway, and
their count is reported.

It records in `forward-2027.json` the commit it ran at, every file of its code (the script,
`calibration_s18i.py`, `analysis_s18.py`, `src/rift_analytics/`, `uv.lock`) that changed
since the tag, and the numpy, pandas, scikit-learn and joblib versions. Any changed file must
be a bug fix under "If the run fails"; anything else is an amendment.

Its one other option, `--stand-in DIR`, runs the same code on DIR's synthetic files under
the same names, for the tests. It skips the date, sha256, git and size checks, refuses the
registered model and the registered 2026 file, and writes to `DIR/out`; its `input.json` and
`forward-2027.json` say it was a stand-in. It is a guard against mistakes, not against a
determined cheat: a copy of the model with a changed byte gets through. The evidence of
order is the public git history and GitHub's timestamps.

It writes to `docs/results/forward-2027/`:

- one drift report per batch (`season.json`, `month-2027-MM.json`, `patch-<name>.json`),
  each exactly what `rift-analytics drift --rule v2 --model models/oe2026/win15.joblib --csv
  <2027 file> <2026 file>` prints for that batch (the script calls the same functions; a test
  checks the season's report against the command's output), and `exit-codes.txt` (0 ok,
  3 alert, 4 too few games, 1 an error such as a month with no game: listed, not judged);
- `forward-2027.json`: the sha256s, the code record, the calibration statistics, and the
  readings below, computed by the script from the registered rules.

The calibration is computed first, in memory, so a failure there (say, games without team
ids) shows no result. Every output is committed unedited (the pre-commit hook may normalise
line endings).

**Other uses of 2027 data before the run.** The 2027 file may be downloaded earlier and used
for other things (the API, a league hypothesis Ahmad registers himself). None of the
statistics here, and no drift check on 2027 games, is computed before the run. Every other
use of 2027 data before the run is noted, when it happens, in
`docs/results/forward-2027/uses-before-run.md`, committed with it.

## Question 1: does the model hold on 2027? (drift, v2, as S18h)

**Rule and code:** `RULES["v2"]` in `src/rift_analytics/drift.py`, unchanged since S18h
(`5ca2c34`): an alert on a batch of 400 or more games when any feature's PSI against the
training games is 0.25 or more (A), excess log loss is 0.02 or more with its 95% interval
above 0 (B), or calibration-in-the-large is 0.05 or more from 0 with its 95% interval
excluding 0 (C). 1,000 bootstrap resamples over games, seed 18, as S18h. A batch under 400
games is "too few games", listed and not judged.

**Batches:** the 2027 season (`--since 2027-01-01 --until 2028-01-01`); each calendar month
of 2027; each 2027 patch named in the file (reported, not counted: patches overlap months).

**Decision rule** (S18h part 3, the year changed), computed by the script, in this order:

1. the season alerts through B or C: **broke**;
2. otherwise, at least k judged months alert through B or C: **part of 2027 broke**, the
   months named. A month is judged when it ran (exit 0 or 3) and has 400+ games; m counts
   them; k is the smallest count with a chance under 5% if each judged month alerted
   independently 5% of the time (k = 2 for m up to 7, 3 for m from 8 to 14; with 0 or 1
   judged months, only the season decides). A month that alerts through A alone doesn't
   count;
3. otherwise, the season alerts through A alone: **the game moved, the model held**;
4. otherwise: **not shown to break**, with the season's excess log loss and
   calibration-in-the-large and their intervals, so a near miss is visible.

**Expected if the model holds:** "not shown to break", as on 2025. On 2026's unchanged
400-game batches v2 alerted 2.5% (search patches) and 1.0% (held-out patches) of the time.
Rule B is one-sided: a model that is too cautious (negative excess log loss, as on 2025)
doesn't alert. Question 2 is where that shows.

## Question 2: the calibration slope, and does the lead-spread reading replicate?

**Statistics**, on the 2027 season's games (the season batch above), with `p` the model's
predicted probability of a blue win, clipped to [1e-6, 1 − 1e-6] as `drift.py` does, and the
fit by maximum likelihood with no penalty (`analysis_s18.logit_fit`, as S18i):

    logit P(blue wins) = a + b · logit(p)

1. **as the features come:** `b_raw`, `p` from 2027's four features as they are;
2. **standardised within 2027:** `b_std`, `p` from 2027's features each multiplied by its
   standard deviation on the model's 7,474 training games over its standard deviation on
   2027's games. No result is used. This is S18i's post hoc rescale, now registered. It is
   not centred: a shift of every feature by a constant moves only the fit's intercept `a`,
   not its slope.
3. **the spread ratio** `c_eff`: the standard deviation of the model's `logit(p)` on the
   training games over its standard deviation on 2027's games (raw features). No result is
   used. Above 1, 2027's leads are narrower. Because the model's logit is linear in the
   features, `c_eff` is the slope that the change of spread alone predicts, and when the
   four per-feature factors are similar `b_std` is close to `b_raw / c_eff` (on 2025, post
   hoc: 1.178 / 1.275 = 0.92 against 0.944).

Described, not part of a reading: the four per-feature factors, each feature's standard
deviation on 2027 and on the training games, and the two standard deviations of `logit(p)`.

**Intervals: 95%, percentile, from a cluster bootstrap by team pair, as S18i.** A cluster is
every 2027 game between the same two teams, whichever side each played (team ids from the
2027 file, `calibration_s18i.pair`). 1,000 resamples, each drawing as many clusters as there
are, with replacement, every game of a drawn cluster kept; **seed 27**. `b_raw` and `b_std`
come from the same resamples, and the 2027 standard deviations behind `b_std` are
re-estimated on each resample (S18i's post hoc held them fixed; re-estimating carries their
uncertainty into the interval). The clusters come from `calibration_s18i.season_frame`, which
also computes a pre-game Elo; Elo is not used here.

**Reading of each slope** (S18i's question 1): interval wholly above 1, **under-confident**;
wholly below 1, **over-confident**; otherwise **not shown to differ from 1**.

**The hypothesis.** When the model's slope departs from 1 on a new season, it is because that
season's 15-minute leads are spread narrower or wider than the training games', while per
standard deviation they separate wins from losses as they did in training. So the slope
should follow the spread: `b_raw` near `c_eff`, `b_std` near 1. On 2027, in this order:

1. `c_eff` within 0.05 of 1: the spread hardly moved, so the hypothesis predicts a slope
   near 1. If `b_raw`'s interval excludes 1 anyway: **does not replicate** (the slope
   departed without the spread moving). Otherwise: **not tested** (no departure, nothing
   for the spread to explain; the numbers are reported).
2. otherwise, `b_raw`'s interval doesn't exclude 1 on the side the spread predicts (wholly
   above 1 when `c_eff` > 1, wholly below 1 when `c_eff` < 1): **does not replicate**. The
   spread moved and the slope didn't follow. This includes a slope that stays near 1 while
   the spread moves, the direct falsifier.
3. otherwise, `b_std`'s interval lies wholly inside **[0.85, 1.15]**: **replicates**, named
   by direction: narrower leads with a slope above 1 (**lead compression**, as on 2025), or
   wider leads with a slope below 1 (**lead expansion**).
4. otherwise: **partly**: the slope moved the way the spread predicts, but not by the amount
   (the standardised slope isn't shown to be near 1). This includes a slope that moves much
   further than the spread predicts.

Why 0.15: a little under the departure S18i found on 2025 (0.18), so a standardised slope
inside it means the spread accounts for a departure of 2025's size. Why 0.05: a results-free
line, so that "not tested" depends on the games' spread, not on their results; on 2026's
held-out games `c_eff` was 1.818 / 1.877 = 0.97, which would be "not tested". The rule and
both margins were written after S18i's post hoc numbers were seen: on 2025 they read
"replicates" (`c_eff` = 1.818 / 1.426 = 1.28; `b_raw` 1.122 to 1.226; `b_std` 0.899 to 0.982,
with fixed factors). That is why 2025 can't count as a test of it and 2027 can.

**What "replicates" shows, and what it doesn't.** It shows that the model's calibration slope
moved with the spread of its own predictions, and that per standard deviation of the
model's logit the results separate about as they did in training, which is close to saying
the model ranks 2027's games about as well (its ROC AUC, in `season.json`, is reported next
to it). It doesn't say why the spread changed: a gold economy that produces smaller leads
and a different mix of games in the file look the same here.

**Not computed:** the 2026 held-out comparison and the Elo question (S18i's question 2).
S18i answered the second on 2025; repeating it on 2027 would be a separate registration.

## If the model breaks: re-train, and say so (fixed now)

**Trigger:** only a drift verdict of "broke" or "part of 2027 broke" (`retrain: true` in
`forward-2027.json`). "The game moved, the model held" doesn't trigger it, and neither does
any calibration reading: S18i's 2025 slope of 1.18 came with a model that was not shown to
break.

**Procedure**, after the run, with 2027 complete, with the code at the tag `prereg-s18k-final`
(or later, with each change named):

1. a fresh database holding the 2027 file alone (`rift-analytics migrate`, `rift-analytics
   load <2027 file>`), as the 2026 model was trained on 2026 alone;
2. `rift-analytics train --out models/oe2027` with its defaults: the newest 2027 patches
   holding 20% of the games are the test set, logistic regression or LightGBM chosen on the
   newest training patches, seed 15, the same four features;
3. on the new model's test patches, both models scored on the same games: log loss, Brier
   score and ROC AUC, and the 2026 model's log loss minus the new one's, with a 95% interval
   from 1,000 team-pair cluster resamples (seed 28), reported;
4. the API's default model becomes the re-trained one if its log loss on those games is the
   lower of the two (the point estimate decides: a model trained on the newer season is the
   better default unless it is worse there); otherwise the 2026 model stays and that is
   reported. Either way the README says the model broke, which months, and what re-training
   gained.

The 2026 model and every 2027 output stay committed or kept, so the forward test can be
re-checked. Testing a re-trained model on 2028 would need its own registration, written
before 2028's games exist.

## If the run fails

- **The first complete run is the registered result.** A run is complete when it writes
  `forward-2027.json`.
- **A bug** is code that does something other than this text says. If the script fails, or
  a bug is found, only the bug is fixed, in its own named commit, and the run repeats on the
  same recorded file. No rule, threshold, seed or statistic changes. A bug found after a
  complete run: both outputs stay committed, the first is the registered result, and the
  second is reported beside it with the difference.
- **The reader.** If `etl` can't parse the 2027 file, only the reader is fixed, and the 2026
  file must still read as 7,474 + 2,312 games (the script checks this).
- **A refusal of the real file** (more than 1% of games outside 2027, fewer than 5,000
  games, another file name) is not a bug. The change that lets it run is committed as a
  labelled amendment, with the reason and with the refusal message, before the analysis
  runs. Only `--record` and the checks will have read the file by then; no statistic has.

## Limits, stated now

- **One season.** A verdict on 2027 is about 2027; a new map or objectives may or may not
  arrive that year.
- **The drift rule's rates come from 2026**, from overlapping batches of one season, so they
  are less certain than their 200 batches suggest (S18h part 3).
- **Clustering is only partly handled.** Team pairs share teams, leagues and patches, so the
  calibration intervals are somewhat too narrow; a reading that only just clears a line is
  weaker than it looks.
- **The standardisation needs the whole season.** It uses 2027's own spread, which a model
  can only know afterwards. It tests a reading, not a fix.
- **The rule and margins were written after the 2025 numbers were seen.** They are fixed
  before 2027's.
- **The guards rest on honesty in the end.** The script refuses mistakes; it can't stop
  someone who edits it. The public history is the check.
- **League-blind by design.** A result here says nothing about any league.

## What changed after the two reviews (2026-12-15, before 2027)

`6e1bbc9` was the first version. Two independent reviews the same night found it weaker
than it should be, and this version changes it, still before any 2027 game exists:

- **The lead-spread rule.** The first rule asked whether standardising removed half the
  departure (on point estimates) and put `b_std` inside [0.85, 1.15]; a slope near 1 with a
  moved spread read "not tested", though it is the direct falsifier, and the rule ignored
  direction. Now the spread ratio `c_eff`, computed without results, decides whether there is
  anything to test, and the slope must follow it, with intervals at each step, named by
  direction.
- **The 2027 standard deviations are re-estimated on each resample** instead of held fixed.
- **Two steps with a commit between them** (`--record`, then the analysis, which needs
  `input.json` committed), instead of one step that wrote `input.json` and the results
  together.
- **The code is pinned** by the tag, the commit and library versions recorded, `uv run
  --locked`.
- **Pre-registered fallbacks** for stray out-of-year games (up to 1%: left out and counted),
  a floor of 5,000 games, and the 2026 file's game counts, instead of open-ended amendments.
- **The stand-in can't read the registered model.**
- After a third, fresh review of these fixes: the 2026 game counts are taken from the 2026
  file alone (a stray 2027-file game dated 2026 would have made the registered run refuse);
  a slope that departs from 1 while the spread stays put now reads "does not replicate"; the
  game floor applies to the season batch; the tag's commit and untracked code files are
  recorded; a missing git is a refusal; a test runs the registered path end to end with git,
  the date and the sha256s faked.
- After the tag `prereg-s18k-final`, the same night, a fourth review found one bug: a 2027
  file the reader empties stopped with a traceback, not a refusal. The fix (a floor on the
  file's complete 2027 games, before the batch is split) is in its own commit after the tag,
  so the run's code record will list `scripts/forward_2027.py` as changed; this is that
  change. The same commit makes the registered-path test date its 2026 stand-in in 2026, so
  it fails on the earlier count logic.
- The failure clauses name the first complete run as the registered result and define a bug;
  re-training's step 4 says the point estimate decides; a drift error inside `check` exits 1
  as the command does; other uses of 2027 data are logged as they happen.

## Amendments (appended after the tag; the text above it is the registration)

**Amendment 1 (2026-12-15, before 2027, S18l audit): a re-run can't replace an uncommitted
result.** The text above makes the first complete run the registered result, and after a bug
fix keeps both outputs committed, but the script left that to the person: run a second time
before committing, it overwrote `forward-2027.json` and the drift reports, so a re-run after a
code change could replace the registered result without a trace (shown by a test that ran the
analysis twice). The analysis now also refuses while an earlier run's `forward-2027.json`
exists and isn't committed as it is. Once it is committed, a re-run is allowed and git keeps
the first. No rule, threshold, seed, batch or statistic changes. Code: `e1d40ff`, after the
tag, so the run's code record lists `scripts/forward_2027.py` as changed (it already did for
`d6c1b93`).

**A note on `d6c1b93`.** Besides the bullet it appended above, that commit reworded the
refusal paragraph under "The run: two steps" in place, to name the floor on the file's
complete 2027 games that it added. The wording at the tag is the registered one; the
reworded paragraph describes that bug fix.

**Found by the same audit and left as registered** (each changes nothing unless it happens,
and each would be visible in the outputs):

- A game in the 2027 file dated outside 2027 is left out of the 2027 batches, but if it also
  had one of the model's training patches (16.01 to 16.15) and wasn't in the 2026 file, it
  would join the training games that the drift reference and the standardisation use. The
  drift reports would still be what the command prints, which reads both files the same way.
  It would show as `reference_games` above 7,474 in `season.json`.
- A 2027 file with no team rows at all (a header and nothing else) stops in the reader with a
  traceback, before any check reads a game. That is the reader case under "If the run fails".

**Correction to amendment 1 (2026-12-15, the same audit, after a fresh review of it).** As
first committed (`e1d40ff`) the refusal looked only at `forward-2027.json`, so committing
that file alone let a second run overwrite the first run's uncommitted drift reports. From
`f3a6175` on, once a `forward-2027.json` exists the analysis refuses while anything in
`docs/results/forward-2027/` is changed, staged or untracked. Still no rule, threshold, seed,
batch or statistic changes. The first bullet above is also too narrow: a game in the 2027
file with one of the training patches joins the training games whatever its date (the
training games are chosen by patch, not date), and when it is dated inside 2027 it isn't
counted as left out either. The sign is the same, `reference_games` above 7,474.

**Amendment 2 (2026-12-15, before 2027, after a re-review of amendment 1): the folder must be
clean before every run, not only once a `forward-2027.json` exists.** Amendment 1, as
corrected, turned the check on only when a `forward-2027.json` was present, so deleting an
uncommitted one, or a run that stopped after writing drift reports and before
`forward-2027.json`, left outputs a later run could overwrite without a trace. The analysis
now refuses whenever anything in `docs/results/forward-2027/` is changed, staged or
untracked. The registered steps already leave it clean (`input.json` and
`uses-before-run.md` are committed before the analysis), so the only new demand is that a
failed run's partial outputs are committed before the run repeats, as "If the run fails"
keeps every output. No rule, threshold, seed, batch or statistic changes; the code record
lists `scripts/forward_2027.py` as changed, as it already did.

**Correction to amendment 2 (2026-12-15, after a fresh review of it).** Its last sentence
cites "If the run fails" for keeping every output; that section keeps both complete runs'
outputs, and the rule that every output is committed unedited is the one under "The run: two
steps". A limit it didn't state: deleting all of a failed run's uncommitted outputs leaves the
folder clean, so a re-run then leaves no trace of it. A git check can't see what was never
committed; the public history is the check, as under "Limits".

**Amendment 3 (2026-12-19, before 2027, S18m audit): ignored files count, and a patch name
can't point outside the folder.** Two gaps in the guards, found by trying them on purpose:
a file in `docs/results/forward-2027/` that git ignores (through `.gitignore`,
`.git/info/exclude` or a global ignore file) didn't count as uncommitted, so a re-run could overwrite it without a
trace; and each patch's report is written to `patch-<name>.json`, so a 2027 file whose patch
column held a name like `x/../../y` would make the run write a `.json` outside that folder
(on Windows, where the path is resolved as text, it does). The analysis now counts ignored
files as uncommitted, and refuses, before any statistic is computed or anything written,
when a 2027 patch name holds anything but ASCII letters, digits, `.`, `_`, `-` or spaces.
Oracle's Elixir's patch names (`16.01`) pass. No rule, threshold, seed,
batch or statistic changes; the code record lists `scripts/forward_2027.py` as changed, as it
already did.
