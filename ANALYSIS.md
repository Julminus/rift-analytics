# What a 15-minute lead is worth: 2026 pro League of Legends, by the numbers

Six questions about early leads, most of them ones a caster gets asked on air, answered from
the professional games played in 2026 (9,786 with 15-minute data; sections 2, 4, 5 and 6 use
subsets, each stated where it's used). Every number below comes from, or is computed from, [`docs/results/analysis-s18.json`](docs/results/analysis-s18.json)
(written by [`scripts/analysis_s18.py`](scripts/analysis_s18.py)) or, for the model, from
[`docs/results/model-s18.json`](docs/results/model-s18.json), except the whole file's figures in "The data" (recorded in
[`docs/results/README.md`](docs/results/README.md#real-data-session-6-2026-12-11)) and section 5's drift-check and 2025
numbers (sources linked in section 5 and in ["Watching for drift"](docs/watching-for-drift.md)) and section 2's
2025 test ([`docs/results/lec-s18n/`](docs/results/lec-s18n/README.md)). Rates come with 95% intervals,
because a league plays a few hundred games a year and a few hundred games are noisy.

> **In short**
> - Every 1,000 gold at 15 multiplies a team's odds of winning by **1.75**: +1,520 makes an
>   even game a 70% favourite, +3,940 a 90% one. Teams 2,000+ behind still won **12.2%**.
> - No evidence that a lead is worth more in some leagues than in others (p = 0.27). The LEC's
>   comeback rate (**20.4%**) is the highest of 32 leagues (a test of one rate for all of them
>   gives p = 0.028), which was noticed before it was tested. On 2025, tested after the
>   prediction was written down, LEC's comebacks were higher again (**20.8%** against 11.7%) and its curve flatter: "replicates"
>   as registered, the flatter curve shown by the game-level test only.
> - Blue won **53.7%**. Probably most of that edge goes with the state of the game at 15; in
>   the model, about 30% of it (8–44%) is left once that state is accounted for.
> - A model on the four 15-minute differences, tested on patches it never saw: log loss
>   **0.503**, picks the winner **74.9%** of the time (always picking blue: 53.9%).
>   Re-training on newer patches gained nothing.
> - First dragon goes with the equivalent of about **+1,170 gold** (960–1,360). Adjusting for
>   team strength (Elo) moves gold's weight by only **5.8%** (9.0% on the probability scale),
>   probably an underestimate. All of these are associations, not effects of a play.

> **Who wrote this.** Claude (an AI assistant) wrote this analysis and the code behind it, on
> 11 December 2026, from the data alone. Nobody who watched these games has checked the
> commentary yet; the numbers are checked against the results files.

**The data.** [Oracle's Elixir](https://oracleselixir.com)'s 2026 file, downloaded on
11 December 2026: 9,966 games from 44 leagues, 1 January to 6 December 2026 (patches 15.24 to
16.23). The 9,786 games with full 15-minute data (42 leagues, 8 January to 6 December,
patches 16.01 to 16.23) are used here; the other 180 lack it (167
"partial" games without a timeline, and 13 marked complete whose 15-minute values are
empty). All data has been aggregated and released by Tim Sevenhuysen of
OraclesElixir.com; game statistics are the property of Riot Games. The file isn't in this
repository.

**How to read it.** Each game is seen from blue's side, so "gold lead at 15" is blue's gold
minus red's at 15:00. Where a number is "side-neutral", blue's average edge is taken out, so
it applies to either side.

## 1. How much is a 15-minute gold lead worth?

![Win rate by gold difference at 15 minutes](docs/img/s18-gold-lead.png)

| Gold lead at 15 | Teams | Won | 95% interval |
|---|---|---|---|
| 0 to +999 | 2,789 | 56.5% | 54.6–58.3% |
| +1,000 to +1,999 | 2,296 | 69.1% | 67.2–70.9% |
| +2,000 to +2,999 | 1,712 | 79.9% | 77.9–81.7% |
| +3,000 to +3,999 | 1,192 | 87.8% | 85.9–89.6% |
| +4,000 to +4,999 | 708 | 92.5% | 90.3–94.2% |
| +5,000 or more | 1,090 | 97.2% | 96.0–98.0% |

(Every game counts twice, once per team, so the teams behind by the same amounts win roughly
the complement: 2.8% at 5,000+ behind.)

**The rule of thumb:** every 1,000 gold at 15 multiplies a team's odds of winning by
**1.75** (log-odds 0.557, 95% interval 0.533 to 0.582). From an even game that means:

- **+1,520 gold** turns a coin flip into a **70%** favourite;
- **+3,940 gold** makes it **90%**.

So a 2k lead at 15 is a real lead (about three games in four), not a decided game. A 5k lead
almost is: teams 5,000+ behind at 15 won 31 of 1,090 times.

**And when the lead doesn't hold:** teams 2,000+ behind at 15 won **12.2%** of the time
(574 of 4,702 games; 11.3–13.2%). The comebacks are longer games: a median of
**34.6 minutes**, against 28.1 when the team ahead closes it out. (That compares games after
the result is known, so it doesn't say that dragging a game out causes a comeback.)

## 2. "That lead means less in this league": does it?

The commentary trope: some leagues are chaotic and a gold lead is worth less there; others
are clinical and a lead is as good as a win. Fitting the same one-line model (win against
gold at 15) separately in each of the 18 leagues with at least 250 games:

![Modelled win probability of a +2k lead, per league](docs/img/s18-league-lead.png)

On the chart, LEC sits at the bottom (a +2k lead modelled at **69.9%**) and HLL, LJL and NACL
at the top (79–80%). It looks like a story. It mostly isn't:

- **A test of "one value for every league" doesn't reject it** (likelihood-ratio
  χ² = 20.1 on 17 degrees of freedom, p = 0.27). Eighteen leagues with a few hundred games
  each can spread out this much by chance alone.
- Picking the top and bottom of 18 intervals and comparing them is the multiple-comparisons
  trap: the extremes of any 18 noisy numbers look different.

**The comeback data leans the same way, a little harder.** LEC also has the highest rate of
comebacks from 2,000+ behind (33 of 162, **20.4%**, 14.9–27.2%), against 12.2% overall.
Across the 32 leagues with at least 60 such games, a test of "the same comeback rate
everywhere" gives p = 0.028: some evidence that leagues differ, but weak once you remember
that LEC was noticed first and tested second.

**On 2025, tested after the prediction was written down** (S18n:
[`docs/prereg-s18n-lec-2025.md`](docs/prereg-s18n-lec-2025.md), results in
[`docs/results/lec-s18n/`](docs/results/lec-s18n/README.md)). The registration predicted both
2026 patterns for 2025, LEC against every other game: a higher comeback rate from 2k down,
and a lower slope. On 2025's 9,224 games:

- comebacks: LEC **20.8%** (20 of 96) against 11.7% (410 of 3,493), +0.091, one-sided
  permutation p = 0.0085;
- slope: LEC **0.463** log-odds per 1,000 gold against 0.629, −0.166, p = 0.0073.

Both pass Holm at 0.05, so the registered reading is **replicates**. The registration also
fixed a qualifier: a team-pair cluster interval, because the same teams meet again and again.
The comeback difference's (+0.014 to +0.183) stays above 0; the slope difference's (−0.314 to
+0.025) reaches 0, so the flatter curve is shown by the game-level test, not by the cluster
interval, and may rest on a few team pairs. Both p-values compare LEC with a pooled mix of
leagues (whose comeback rates differ among themselves, p = 0.0086 on 2025), so they show LEC
differed from that pool, a weaker claim than "LEC is unusual among leagues". Reported, not tested: LEC was 2nd of 29 leagues on
comebacks in 2025 (HC first) and the flattest of 15 on slope; one slope for all 15 big leagues
is still not rejected (p = 0.17).

**What a caster can say:** "LEC teams came back from 2k or more down about one game in five, in 2026
and again in 2025, against about one in eight elsewhere" is true, and the second season was
a test, not a look. (It says nothing about why.) "A lead is worth less in the LEC" points the
same way in both seasons, but it is the weaker half: a test across the big leagues doesn't
reject one value for all of them, and its 2025 support doesn't survive the cluster interval.

## 3. Blue side: where does the edge come from?

Blue won **53.7%** of games (5,254 of 9,786; 52.7–54.7%). That is about 360 more blue wins
than a coin would give. There is no evidence that any league differs from that rate (χ² = 16.1 on 17 degrees of
freedom, p = 0.51, the 18 leagues with 250+ games), though a test that doesn't reject isn't
proof that they're all the same.

**Probably more of it is built before 15:00 than after, but not all of it:**

- Blue is ahead at 15 in **52.8%** of games, by **+291 gold** on average (229 to 354).
- Take the model of the result on the four 15-minute differences, keep every game's own
  state at 15 and remove blue's side term: blue's predicted win rate drops from 53.7% to
  52.6%. So about **30%** of blue's edge is left after 15 minutes (bootstrap interval
  **8% to 44%**); the rest goes with the state at 15.
- Asked another way, with everything level at 15 the model puts blue at **51.6%**
  (50.4–52.9%), which is 45% of the edge (12% to 66%). The two answers differ because a
  logistic model's side term is worth less, averaged over real games, than it is at a dead
  even state; the first is the one that describes the games as played. Either way, part of
  blue's edge comes after 15.
- The raw check is too noisy to settle it: in games within 500 gold at 15 (1,402), blue won
  49.5% (46.9–52.1%), an interval that includes both 50% and the model's 51.6%.

**One early objective goes the other way:** red took **first dragon in 60.1%** of games
(5,879 of 9,779 where someone took it; 59.1–61.1%).

## 4. What is first dragon worth, in gold?

Fitting win against gold at 15, first dragon and first blood together, then dividing each
objective's weight by gold's:

| | In gold at 15 | 95% interval |
|---|---|---|
| **First dragon** | **about +1,170 gold** | 960 to 1,360 (bootstrap, 1,000 resamples) |
| First blood | about −380 gold, but not robust (below) | −560 to −190 |

(The 7 games in which nobody took a dragon are left out: 9,779 games.) At the same gold lead,
the team with first dragon is about as well off as a team with 1,170 more gold and no dragon.
First dragon's effect holds with XP, CS and kill differences in the model too (log-odds
0.61, against 0.65 without them, p < 0.001); the gold equivalent isn't re-estimated with
them. In the 1,402 games within 500 gold at 15, the first-dragon team won **55.3%**
(52.7–57.9%).

Three warnings before quoting it:

- **The file doesn't say when the first dragon died.** (Background, not from this data: it
  first spawns at 5:00, so it is usually taken before 15:00.) In any game where it fell after
  15, it is part of what happened after 15, not the state at 15.
- **First dragon carries the dragons after it.** (Background: the first dragon starts the
  race to a dragon soul.) The number includes whatever comes with having taken the first; it
  is an association, not what one dragon buff does.
- **Don't quote the first-blood number.** Against gold alone it comes out at −380 gold, but
  with XP, CS and kill differences in the model it halves and is no longer clearly different
  from zero (log-odds −0.10, p = 0.056). One guess at why it moves, which this data doesn't
  test: first blood's gold is already inside the gold lead, so at the same lead the
  first-blood team got less of it from farm and plates.

## 5. Can a model call the game at 15?

The project's model ([`MODEL_CARD.md`](MODEL_CARD.md)) takes side and the gold, XP, CS and
kill differences at 15 and returns a win probability. It was trained on patches 16.01–16.15
(7,474 games) and scored on the newest patches, 16.16–16.23 (2,312 games), which it never
saw:

| On the 2,312 newest games | Logistic regression (chosen) | LightGBM | Always say "blue, 53.6%" |
|---|---|---|---|
| Log loss (lower is better) | **0.503** | 0.508 | 0.690 |
| Brier score (lower is better) | **0.168** | 0.170 | 0.249 |
| ROC AUC | **0.830** | 0.826 | 0.5 |
| Picks the winner | 74.9% | 74.4% | 53.9% |

The simpler model wins: with four closely related inputs, the trees found nothing a straight
line missed. The choice was made
on validation patches inside the training data, before these test scores were computed.

![Calibration on held-out patches](docs/img/s18-calibration.png)

**Is "72%" really 72%?** Mostly. In 9 of the 10 probability bins, the prediction falls inside
the 95% interval of the observed blue win rate. The exception is the 30–40% bin
(predicted 35.1%, observed 28.4% in 211 games, interval 22.8–34.9%); with 10 bins, a miss
somewhere is close to a coin flip (about 40%) even for a perfectly calibrated model. On air: "the model says 72%" is a fair number to
quote; "the model says 72.4%" is false precision.

**Does it go stale from patch to patch?** Not in 2026. As written down before the run
([`docs/prereg-s18c-staleness.md`](docs/prereg-s18c-staleness.md)), the shipped model (fitted
once on 16.01–16.15) was compared on each of the six test patches with the same pipeline
re-fitted on every earlier patch. Re-training gained nothing: on the 2,312 test games it was
0.0001 *worse* in log loss (frozen minus re-trained −0.0001, bootstrap −0.0004 to 0.0001;
expected "less than 0.005"), and no patch differs by more than 0.0025 (16.23, 19 games).
Three things limit this. The re-trained fit always contains all 7,474 frozen games plus only
620 to 2,293 newer ones. On 16.16 (620 of the test games) the two are the same model by
construction. And "every earlier patch" includes some games played after a test patch began,
as in the main split. So, narrowly: adding the newer patches didn't improve 2026 predictions.

**Would a drift check have agreed?** It raised no alarm, which is weak support rather than
proof. `rift-analytics drift`, with its alert rule written down first
([`docs/prereg-s18f-drift.md`](docs/prereg-s18f-drift.md)), raised no alert on any held-out
patch or month with 100+ games. But it is not a sensitive smoke alarm: it caught a 50% gold
inflation in only 75.5% of 300-game batches, and on random 300-game batches of the same
held-out games it alerted 7% of the time. Post hoc: two overlapping pairs of windows had a
calibration interval just excluding 0, 16.16 and August with blue winning 3.3 and 3.4 points
more than predicted, 16.17 and September 3.5 and 3.6 points less; after looking at nine
windows, that is a weak signal, and it is under the rule's 5-point line (["Watching for drift"](docs/watching-for-drift.md#measured-on-2026)
has the full table). On the 2025 season, under a v2 rule registered
first, it found the model not shown to break; post hoc, its negative excess log loss there is consistent with
under-confidence (probabilities too close to 50%), which a follow-up registered first then
measured: calibration slope 1.18 (1.12 to 1.23), and on rated games the gap to 2026 is not
explained by team strength as Elo measures it. Post hoc, not registered: 2025's 15-minute
leads were about 20% smaller and meant about as much, slightly less: with the features
rescaled to the training spread the slope is 0.94 (0.90 to 0.98), which is consistent with
2025's leads being narrower for reasons this can't identify (pace, economy, meta, or a
different mix of games in the file), not with a model that is timid in general ([`docs/results/calibration-s18i.md`](docs/results/calibration-s18i.md))
([`docs/results/drift-2025/`](docs/results/drift-2025/README.md)). For 2027 it
is the first thing to run.

**What the model can't see:** the draft, the scaling of the two compositions, who is on the
map at 15:00, the dragons and other objectives taken so far, objective timers, and team
quality. It is the state of the game at
15, not a preview of the next 15 minutes.

## 6. Is a lead really just "the better team"?

The obvious objection to section 1: good teams get leads *and* win from anywhere, so part of
"a lead is worth X" could be "good teams get leads". To check it without choosing the method
after seeing the answer, the method and an expected result were committed first
([`docs/prereg-s18b-team-strength.md`](docs/prereg-s18b-team-strength.md)): an Elo rating for
every team before each game (start 1,500, K = 20, all 9,966 games in date order), then the
gold-lead model with and without the Elo difference, on the 7,445 games where both teams had
already played at least 10. (On this subset gold's coefficient without Elo is 0.546, a
little below section 1's 0.557 on all 9,786 games.)

| | Without Elo | With Elo |
|---|---|---|
| Gold at 15, log-odds per 1,000 | 0.546 (0.518–0.574) | 0.514 (0.486–0.542) |
| Elo difference, log-odds per 100 points | – | 0.464 (0.401–0.527) |

**As registered:** gold's coefficient shrinks by **5.8%** (bootstrap 4.9–6.8%) once Elo is
in, below the expected 10–30%. Stronger teams do get leads (the Elo difference and the gold
difference at 15 correlate at 0.36). K = 10, K = 30 and a 20-game minimum give 5.2%, 6.1%
and 5.7%.

**Two post-hoc caveats (added after a review, not registered):**

- **The scale.** A logistic coefficient tends to grow whenever another predictor of the
  result joins the model, even one unrelated to gold, so the 5.8% understates the change in
  gold's association once Elo is adjusted for. On the probability scale (gold's average
  marginal effect) the change is 9.0%, and in a linear probability model 10.0% (no interval
  computed for either). The registered 10–30% was for the log-odds scale, so these aren't
  held against it.
- **Elo is a rough measure of strength.** Ten games deep, K = 20, and leagues linked only
  through a few international events: a noisy rating likely adjusts for less than true
  strength would, so read 5.8–10% as a lower bound on how much of gold's association is team
  strength, not as a measured share.

**Also post hoc:** an added gold × Elo interaction is 0.011 per 100 Elo points of gap
(−0.019 to 0.041), so there is no sign that a lead's value depends on whether the leading
team is the stronger one; the interval allows gold's coefficient to move by roughly −4% to
+8% per 100 points of gap. (It doesn't test whether leads matter more between two strong
teams than between two weak ones.)

**Registered, and bigger than expected:**

- **Team strength adds to the prediction.** On the model's split (trained on 16.01–16.15,
  tested on the 2,085 of these games from 16.16–16.23), adding the Elo difference to the four
  15-minute features lowers the test log loss from 0.5095 to **0.4964**, a drop of 0.013,
  more than the registered "less than 0.01".

The project's main model keeps its four features, so it still answers "what is this state
worth" without the teams. Since 12 December 2026 `rift-analytics train` also fits the
four features plus the Elo difference (same split, same rated games, the production
logistic regression; the same 0.5095 and 0.4964 to four decimals) and the API uses it when
a prediction names both teams ([`MODEL_CARD.md`](MODEL_CARD.md)). (These log losses are on
a subset with a different fit, so they don't compare with section 5's 0.503.)

## Limits

- **One year, apart from sections 2 and 5.** Every number is 2026's except section 5's 2025 ones: the
  2026 model's registered checks on 2025 (the drift run, and the calibration slope with its Elo check) and post hoc
  readings beside them (what its negative excess log loss means, and 2025's smaller leads with
  the rescaled slope), and section 2's registered LEC test on 2025. Nothing else here,
  sections 1, 3, 4 and 6 and the rest of section 2 included, has been checked on another season.
- **Team strength is one Elo rating.** Section 6 uses a simple rating with no side advantage,
  no margin of victory and one pool for every league; a team listed under a new id would
  restart at 1,500 (section 6 says what a noisy rating means). Sections 1 to 5 don't control
  for team strength at all.
- **Observational data.** Every "worth" above is an association across thousands of games,
  not the effect of a play. Nothing here says what a team *should* do.
- **Games aren't independent.** Every interval treats games as independent draws, but the
  same teams play each other again, often in the same series. The intervals are somewhat
  too narrow, and the p-values somewhat too small.
- **Mostly not the top leagues.** LPL, LCK, LEC, LCS, LCP and CBLOL together are 2,303 of the
  9,786 games analysed (23.5%); the rest are regional, academy and tier-2 leagues. The
  international events (Worlds, MSI, First Stand, the Esports World Cup) are 458 games. The rates above are
  for pro League as a whole, not for the top level.
- **League codes are Oracle's Elixir's.** Short ones (HLL, LIT, CD, EM, ...) are used as the
  file has them.

## Reproduce it

```bash
uv sync
docker compose up -d --wait postgres
# An empty database, so nothing else loaded mixes in (the loader never deletes other games):
docker compose exec -T postgres psql -U rift -d rift -c "create database rift_2026"
export RIFT_DATABASE_URL=postgresql+psycopg://rift:rift@127.0.0.1:5433/rift_2026
uv run rift-analytics migrate
uv run rift-analytics load data/raw/2026_LoL_esports_match_data_from_OraclesElixir.csv
uv run rift-analytics train --out models --json docs/results/model-s18.json
uv run python scripts/analysis_s18.py --json docs/results/analysis-s18.json --img docs/img
```

The CSV comes from <https://oracleselixir.com/tools/downloads> (`uv run rift-analytics
fetch 2026` tries Google Drive; download it by hand if Drive reports its quota). Oracle's
Elixir updates the file every six hours, so a later download has more games and slightly
different numbers; the results files record the date range used.
