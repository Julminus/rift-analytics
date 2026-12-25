# What's next

Moved from the [README](../README.md#whats-next), which has the short version.

1. **The LEC hypothesis on 2027, and why.** 2026 hinted that LEC games swing more (the
   flattest gold-lead curve, and the most comebacks from 2k down among the 32 leagues with 60+
   such games), noticed in the same data. On 2025 it was registered first and then run
   ([`docs/prereg-s18n-lec-2025.md`](prereg-s18n-lec-2025.md)): **replicates**, the
   comeback half's team-pair cluster interval (narrowly) above 0, the slope half's reaching 0
   ([`docs/results/lec-s18n/`](results/lec-s18n/README.md)). Left: the same test on
   2027 (no 2027 game seen yet, so a prediction can still be made blind), with an interval
   that allows for teams rather than team pairs; and the "why", which nothing here tests
   (how evenly matched LEC teams are, draft or format).
2. **Watch drift across seasons.** Within 2026, re-training before each patch gained nothing
   (gain in log loss −0.0001; [`ANALYSIS.md`](../ANALYSIS.md#5-can-a-model-call-the-game-at-15)); a
   new season, with a new map or objectives, is where it could break. The check is built and
   measured ([Watching for drift](watching-for-drift.md)), and a v2 rule and the exact 2025
   run were registered ([`docs/prereg-s18h-drift-2025.md`](prereg-s18h-drift-2025.md))
   and run: on 2025 the model is not shown to break
   ([`docs/results/drift-2025/`](results/drift-2025/README.md)). The 2027 forward test,
   and the re-training if it alerts, are registered
   ([`docs/prereg-s18k-2027.md`](prereg-s18k-2027.md)) and scripted
   (`scripts/forward_2027.py`); what is left is to run it once 2027 is over (from 2028-01-08).
3. **Test the lead-compression reading on 2027.** Post hoc, the 2026 model's slope above 1
   on 2025 matches 2025's smaller 15-minute leads
   ([`docs/results/calibration-s18i.md`](results/calibration-s18i.md)). It can't be
   registered on 2025 now that the answer is seen. On 2027 it is registered first: the
   calibration slope with the features as they come and standardised within the season, and
   what counts as "replicates" ([`docs/prereg-s18k-2027.md`](prereg-s18k-2027.md)). It
   runs with item 2.
