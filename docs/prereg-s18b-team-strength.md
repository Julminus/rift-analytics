# Team strength and the value of a gold lead: written before the run (2026-12-11)

Written and committed before any team-strength number was computed, so the method can't be
tuned to the answer.

**Question.** How much of "each 1,000 gold at 15 multiplies the odds of winning by 1.75"
([`ANALYSIS.md`](../ANALYSIS.md), section 1) is really "better teams get leads"?

**Method, fixed now:**

1. **Team strength = Elo before the game.** Every team starts at 1,500; after each game
   (all 9,966 games with a result, partial ones included, in date order, ties in time broken
   by game id), the winner gains `K × (1 − expected)` and the loser loses the same, with
   `expected = 1 / (1 + 10^(−(own − opponent) / 400))` and **K = 20**. No side advantage, no
   margin of victory, no reset between splits, one pool for all leagues (international
   events link them).
2. **Games used:** the 9,786 with 15-minute data where both teams had played at least
   **10 games** before this one (earlier ratings are mostly noise). The count is reported.
3. **Two models on exactly those games,** from blue's side: (a) win ~ gold at 15 (per
   1,000); (b) win ~ gold at 15 + Elo difference (per 100 points). Reported: gold's
   log-odds in each with its 95% interval, the relative change (a − b) / a with a seeded
   bootstrap interval (1,000 resamples), and Elo's own coefficient.
4. **Also reported:** the correlation between the Elo difference and the gold difference at
   15, and, on the model's own split (train patches 16.01–16.15, test 16.16–16.23), the test
   log loss of the four-feature model with and without the Elo difference. The production
   model and the API don't change either way: Elo needs the teams, which the API's
   prediction input doesn't take.
5. **Sensitivity:** K = 10 and K = 30, and a 20-game minimum, reported beside the main
   result, not chosen from.

**Expectation, written now:** gold's coefficient shrinks by **10% to 30%** once Elo is in,
and Elo adds a little held-out accuracy (log loss down by less than 0.01). Whatever the
result, it goes into ANALYSIS.md as measured, including if the expectation is wrong.
