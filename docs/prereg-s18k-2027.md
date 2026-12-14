# The 2027 forward test, registered before any 2027 game exists (2026-12-15)

The 2026 win model has been tested on games it wasn't trained on twice, both times looking
back: on 2026's later patches (S18f, S18h) and on 2025, the season before its own (S18h's
drift run, "not shown to break"; S18i's calibration slope, 1.18 on 2025). The forward test is
2027, the season after the model's. Oracle's Elixir has no 2027 file yet, so no 2027 game can
have been seen by anyone, me included. This file fixes, before that changes, what will be
computed on 2027, what each result will mean, and what happens if the model breaks. Fixes
from this session's reviews are made in their own commits, all before 2027-01-01, when no
2027 game can exist; git shows each. From 2027-01-01 on, any change is an amendment, labelled
with its date and reason, and anything decided after the run is labelled post hoc.

Two questions, from the README's What's next (items 2 and 3):

1. **Does the 2026 model hold on 2027?** The drift check, with S18h's v2 rule, on the season
   and on each month, read by S18h's decision rule.
2. **Does the lead-compression reading replicate?** On 2025, after S18i's registered result
   was seen, the model's slope above 1 matched 2025's narrower 15-minute leads: with each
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
  S18i read). Not a fresh download: Oracle's Elixir republishes its files. The drift check
  needs it for the training games (the reference: 7,474 games), the standardisation for their
  spread.
- **2027:** `data/raw/2027_LoL_esports_match_data_from_OraclesElixir.csv`, Oracle's Elixir's
  yearly file under its usual name (`<year>_LoL_esports_match_data_from_OraclesElixir.csv`),
  unedited. `rift-analytics fetch` doesn't know the 2027 file's Drive id yet; downloading it
  by hand into `data/raw` under that name is the same file. Read with the 2026 file, as S18h
  read 2025 (`model.games_from_csv([2027 file, 2026 file])`). Games without a patch are left
  out, as in training.
- **Its sha256, recorded at the first read.** The first thing the script does with the 2027
  file is write its sha256, size, modification time and the time of reading to
  `docs/results/forward-2027/input.json`, before it reads a row. A later run on a file with
  another sha256 is refused, so a re-run (see "If the run fails") can only be on the same
  file.
- **When:** once, on the first download of the 2027 file made on or after **2028-01-08**, a
  week into 2028 so the season's last games are in it. The 2027 season is the games dated
  2027-01-01 up to 2028-01-01. Before that date this code computes none of the statistics
  below on any 2027 game, and the script refuses to run. The file may be downloaded earlier
  and used for other things (the API, Ahmad's own tests); every such use of 2027 data before
  the run is listed in the result.

## The script

[`scripts/forward_2027.py`](../scripts/forward_2027.py), committed with this file and its
tests (`tests/test_forward_script.py`). From the repository root, one command:

    uv run --no-sync python scripts/forward_2027.py

It refuses, with a message and exit 1, before reading a 2027 row if: the date (UTC) is before
2028-01-08; the model, its metadata or the 2026 file is missing or has another sha256; the
2027 file is missing or isn't the one whose sha256 the first read recorded. After the first
read, it refuses if any complete game in the 2027 file is dated outside 2027 (a renamed 2026
file, or a file of another season). It has no option to point it at other files. Its one
option, `--stand-in DIR`, runs the same code on DIR's files under the same names, skips the
date and sha256 checks, writes to `DIR/out`, marks every output as a stand-in, and refuses
the registered 2026 file; the tests use it on synthetic games.

It writes to `docs/results/forward-2027/`:

- `input.json`: the 2027 file's sha256 and size, as above;
- one drift report per batch (`season.json`, `month-2027-MM.json`, `patch-<name>.json`),
  each exactly what `rift-analytics drift --rule v2 --model models/oe2026/win15.joblib --csv
  <2027 file> <2026 file>` prints for that batch (the script calls the same functions; a test
  checks the season's report against the command's output), and `exit-codes.txt` (0 ok,
  3 alert, 4 too few games, 1 an error such as a month with no game: listed, not judged);
- `forward-2027.json`: the sha256s, the calibration statistics, and the readings below,
  computed by the script from the registered rules.

Every output is committed unedited (the pre-commit hook may normalise line endings).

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

## Question 2: the calibration slope, and does lead compression replicate?

**Statistics**, on the 2027 season's games (the season batch above), with `p` the model's
predicted probability of a blue win, clipped to [1e-6, 1 − 1e-6] as `drift.py` does, and the
fit by maximum likelihood with no penalty (`analysis_s18.logit_fit`, as S18i):

    logit P(blue wins) = a + b · logit(p)

1. **as the features come:** `b_raw`, `p` from 2027's four features as they are;
2. **standardised within 2027:** `b_std`, `p` from 2027's features each multiplied by its
   standard deviation on the model's 7,474 training games over its standard deviation on
   2027's games (not centred; no result used). This is S18i's post hoc rescale, now
   registered. The four factors are estimated once, on all of 2027's games, and held fixed
   in the bootstrap, as in S18i.

Described, not part of a reading: the four factors, each feature's standard deviation on
2027 and on the training games, and the standard deviation of the model's `logit(p)` on both.

**Intervals: 95%, percentile, from a cluster bootstrap by team pair, as S18i.** A cluster is
every 2027 game between the same two teams, whichever side each played (team ids from the
2027 file, `calibration_s18i.pair`). 1,000 resamples, each drawing as many clusters as there
are, with replacement, every game of a drawn cluster kept; **seed 27**. `b_raw` and `b_std`
come from the same resamples. The clusters come from `calibration_s18i.season_frame`, which
also computes a pre-game Elo; Elo is not used here.

**Reading of each slope** (S18i's question 1): interval wholly above 1, **under-confident**;
wholly below 1, **over-confident**; otherwise **not shown to differ from 1**.

**The lead-compression hypothesis.** If the model's slope departs from 1 on a new season, it
is because that season's 15-minute leads are spread wider or narrower than the training
games', and per standard deviation they mean about what they meant in training. On 2027,
in this order:

1. `b_raw`'s interval includes 1: **not tested** (there is no departure for the spread to
   explain), with the numbers;
2. otherwise, standardising doesn't remove at least half the departure, that is
   |b_std − 1| > |b_raw − 1| / 2 (point estimates; this includes a rescale that overshoots
   to the other side): **lead compression does not replicate**;
3. otherwise, `b_std`'s interval lies wholly inside **[0.85, 1.15]**: **lead compression
   replicates**;
4. otherwise: **inconclusive** (most of the departure goes, but the standardised slope isn't
   shown to be near 1).

Why 0.15: it is a little under the departure S18i found on 2025 (0.18), so a standardised
slope inside it means the spread accounts for a departure of 2025's size. The margin was
chosen after S18i's post hoc numbers were seen: on 2025 they read "replicates" under this
rule (b_raw 1.178, 1.122 to 1.226; b_std 0.944, 0.899 to 0.982; 0.056 ≤ 0.089). That is why
2025 can't count as a test of it and 2027 can.

**Not computed:** the 2026 held-out comparison and the Elo question (S18i's question 2).
S18i answered the second on 2025; repeating it on 2027 would be a separate registration.

## If the model breaks: re-train, and say so (fixed now)

**Trigger:** only a drift verdict of "broke" or "part of 2027 broke" (`retrain: true` in
`forward-2027.json`). "The game moved, the model held" doesn't trigger it, and neither does
any calibration reading: S18i's 2025 slope of 1.18 came with a model that was not shown to
break.

**Procedure**, after the run, with 2027 complete:

1. a fresh database holding the 2027 file alone (`rift-analytics migrate`, `rift-analytics
   load <2027 file>`), as the 2026 model was trained on 2026 alone;
2. `rift-analytics train --out models/oe2027` with its defaults: the newest 2027 patches
   holding 20% of the games are the test set, logistic regression or LightGBM chosen on the
   newest training patches, seed 15, the same four features;
3. on the new model's test patches, both models scored on the same games: log loss, Brier
   score and ROC AUC, and the 2026 model's log loss minus the new one's, with a 95% interval
   from 1,000 team-pair cluster resamples (seed 28);
4. the API's default model becomes the re-trained one if its log loss on those games is the
   lower of the two; otherwise the 2026 model stays and that is reported. Either way the
   README says the model broke, which months, and what re-training gained.

The 2026 model and every 2027 output stay committed or kept, so the forward test can be
re-checked. Testing a re-trained model on 2028 would need its own registration, written
before 2028's games exist.

## If the run fails

If the script fails on a bug, only the bug is fixed, the fix is committed and named, and the
run repeats on the same file (the recorded sha256 enforces it); no rule, threshold, seed or
statistic here changes. If Oracle's Elixir's reader can't parse the 2027 file, only the
reader is fixed, and that is reported. A silent bug found after the results are seen is fixed
the same way; both outputs stay committed and the difference is reported. If the script
refuses the real file (say a game is dated outside 2027, or the file is named differently),
the change that lets it run is committed as a labelled amendment, with the reason, before it
runs.

## Limits, stated now

- **One season.** A verdict on 2027 is about 2027; a new map or objectives may or may not
  arrive that year.
- **The drift rule's rates come from 2026**, from overlapping batches of one season, so they
  are less certain than their 200 batches suggest (S18h part 3).
- **Clustering is only partly handled.** Team pairs share teams, leagues and patches, so the
  calibration intervals are somewhat too narrow; a reading that only just clears a line is
  weaker than it looks.
- **The standardisation needs the whole season.** It uses 2027's own spread, which a model
  can only know afterwards. It tests a reading, not a fix. And because the model's logit is
  linear in the features, `b_std` is close to `b_raw` times the ratio of the two seasons'
  logit spreads; the test is whether that ratio accounts for the departure, which is the
  hypothesis.
- **The margin (0.15) and the rule were written after the 2025 numbers were seen.** They are
  fixed before 2027's.
- **League-blind by design.** A lead-compression result says nothing about any league.
