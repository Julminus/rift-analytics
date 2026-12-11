# Does the model go stale across patches? Written before the run (2026-12-11)

Committed before any number below was computed.

**Question.** The model is trained once, on patches 16.01–16.15, and scored on 16.16–16.23
([`MODEL_CARD.md`](../MODEL_CARD.md)). Would re-training it before each new patch predict that
patch better?

**Method, fixed now:**

1. Games: the 9,786 with 15-minute data, the model's four features, from blue's side, as
   `model.load_games` returns them. Patches in version order (all are `16.NN` after 15.24).
2. For each test patch P in 16.16, 16.17, 16.18, 16.20, 16.22, 16.23:
   - **frozen:** the logistic-regression pipeline from `model.make_models()`, fitted once on
     16.01–16.15 (the production split);
   - **re-trained:** the same pipeline fitted on every game from a patch before P;
   - both scored on P's games: log loss and Brier.
3. Reported per patch (games, both log losses) and pooled over all test games: the mean
   difference in per-game log loss (frozen minus re-trained) with a seeded bootstrap 95%
   interval over games (1,000 resamples, seed 18).
4. No choice is made from it; the production model doesn't change.

**Expectation, written now:** re-training helps by less than 0.005 in pooled log loss, with
an interval that includes 0: twelve patches of training data already cover most of the
game's variety, and the four 15-minute differences mean much the same from patch to patch.
