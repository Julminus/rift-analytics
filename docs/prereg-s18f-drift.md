# Would a drift check catch a broken model on a new season? Written before the run (2026-12-13)

Committed before the drift check's code ran on any real game. Nothing below changes after
the results are in; anything decided later is labelled post hoc.

**Question.** The win-probability model is trained once, on patches 16.01–16.15
([`MODEL_CARD.md`](../MODEL_CARD.md)). A new season can change the game (map, objectives,
gold income). `rift-analytics drift` is meant to say, from a batch of new games with their
results, whether the model can still be trusted. Before it is used on 2027, it is measured on
2026, where re-training per patch gained nothing ([`ANALYSIS.md`](../ANALYSIS.md) section 5),
so the right answer is known to be "no alert", and on batches broken on purpose, where the
right answer is "alert".

**The check, fixed now** (`src/rift_analytics/drift.py`):

1. Reference: the model's training window, the games of the patches listed in its
   `win15.json` (`trained_on_patches`). Batch: the games asked for (patches or a date
   window), never a game of a training patch.
2. Feature drift: the population stability index (PSI) of each of the four model features,
   batch against reference, in 10 bins cut at the reference's deciles (repeated cut points
   merged, so a discrete feature such as the kill difference gets fewer bins), each bin's
   share floored at 0.0001.
3. Performance on the batch, each with a 95% percentile bootstrap interval (1,000 resamples
   of games, seed 18): log loss, Brier score, ROC AUC, calibration-in-the-large (observed
   blue win rate minus mean predicted probability), and **excess log loss**: the batch's log
   loss minus the log loss the model itself expects on those games (the mean binary entropy
   of its predictions). For a calibrated model the excess is 0 whatever the mix of close and
   lopsided games, which raw log loss is not; for logistic regression it is 0 on its own
   training games by construction.
4. **Alert rule.** A batch of fewer than 100 games gets the verdict "too few games" and no
   alert. Otherwise it alerts if any of:
   - **A.** a feature's PSI is 0.25 or more (the usual "major shift" line);
   - **B.** excess log loss is 0.02 or more **and** its interval's lower end is above 0;
   - **C.** calibration-in-the-large is 0.05 or more away from 0 **and** its interval
     excludes 0.

   Each of B and C needs both a size that matters and an interval that excludes no change,
   so a small but real bias in a big batch, or a big but noisy one in a small batch, doesn't
   alert. ROC AUC, Brier and raw log loss are reported, not alerted on: they move with the
   mix of games as well as with the model.

**Measurement on 2026, fixed now** (`scripts/drift_s18f.py`, from the raw 2026 CSV, no
database): the production model (`models/oe2026/win15.joblib`, fitted on 16.01–16.15)
against:

1. each held-out patch (16.16, 16.17, 16.18, 16.20, 16.22, 16.23);
2. each calendar month of the held-out patches' games;
3. all 2,312 held-out games together.

**False alarms and power, fixed now:** 200 batches of 300 games, each drawn without
replacement from the 2,312 held-out games (seed 18), each checked as drawn (the false-alarm
rate) and after each of these breaks, applied to the same 200 batches:

- `gold_diff_15` multiplied by 1.25, 1.5 and 2 (a gold economy the model wasn't fitted on;
  results kept);
- results flipped for 5%, 10% and 20% of the games at random (games less decided at 15);
- blue's wins turned into losses for 10% and 20% of the games blue won (a side advantage
  that changed).

Reported for each: the share of batches that alert, and which part of the rule fired.

**Expectations, written now:**

- No 2026 window with 100+ games alerts (16.23 has about 19 games and is "too few").
- Unchanged batches alert at most 5% of the time.
- Gold ×1.5 and ×2, results flipped for 10% and 20%, and blue's wins cut by 20% alert in at
  least 80% of batches; the milder breaks (gold ×1.25, 5% flipped, blue's wins cut by 10%)
  are reported whatever they show.
