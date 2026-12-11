# What a 15-minute lead is worth: 2026 pro League of Legends, by the numbers

Four questions a caster gets asked on air, answered from 9,786 professional games played in
2026. Every number below comes from [`docs/results/analysis-s18.json`](docs/results/analysis-s18.json)
(written by [`scripts/analysis_s18.py`](scripts/analysis_s18.py)) or, for the model, from
[`docs/results/model-s18.json`](docs/results/model-s18.json). Rates come with 95% intervals,
because a league plays a few hundred games a year and a few hundred games are noisy.

> **Who wrote this.** Claude (an AI assistant) wrote this analysis and the code behind it, on
> 11 December 2026, from the data alone. Nobody who watched these games has checked the
> commentary yet; the numbers are checked against the results files.

**The data.** [Oracle's Elixir](https://oracleselixir.com)'s 2026 file, downloaded on
11 December 2026: 9,966 games from 44 leagues, 1 January to 6 December 2026 (patches 15.24 to
16.23). The 9,786 games with full 15-minute data are used here (the other 180 are "partial":
no timeline). All data has been aggregated and released by Tim Sevenhuysen of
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

(Every game counts twice, once for each team, so the table is symmetric: the teams behind by
the same amounts win the complement.)

**The rule of thumb:** every 1,000 gold at 15 multiplies a team's odds of winning by
**1.75** (log-odds 0.557, 95% interval 0.533 to 0.582). From an even game that means:

- **+1,520 gold** turns a coin flip into a **70%** favourite;
- **+3,940 gold** makes it **90%**.

So a 2k lead at 15 is a real lead (about three games in four), not a decided game. A 5k lead
almost is: teams 5,000+ behind at 15 won 31 of 1,090 times.

**And when the lead doesn't hold:** teams 2,000+ behind at 15 won **12.2%** of the time
(574 of 4,702 games; 11.3–13.2%). Those comebacks take time: their median length is
**34.6 minutes**, against 28.1 when the team ahead closes it out. A trailing team's best
friend is the clock.

## 2. "That lead means less in this league": does it?

The commentary trope: some leagues are chaotic and a gold lead is worth less there; others
are clinical and a lead is as good as a win. Fitting the same one-line model (win against
gold at 15) separately in each of the 18 leagues with at least 250 games:

![Modelled win probability of a +2k lead, per league](docs/img/s18-league-lead.png)

On the chart, LEC sits at the bottom (a +2k lead modelled at **69.9%**) and HLL, LJL and NACL
at the top (79–80%). It looks like a story. It mostly isn't:

- **A test of "one value for every league" doesn't reject it** (likelihood-ratio
  χ² = 20.1 on 17 degrees of freedom, p = 0.27). Eighteen leagues with a few hundred games
  each spread out this much by chance alone.
- Picking the top and bottom of 18 intervals and comparing them is the multiple-comparisons
  trap: the extremes of any 18 noisy numbers look different.

**The comeback data leans the same way, a little harder.** LEC also has the highest rate of
comebacks from 2,000+ behind (33 of 162, **20.4%**, 14.9–27.2%), against 12.2% overall.
Across the 32 leagues with at least 60 such games, a test of "the same comeback rate
everywhere" gives p = 0.028: some evidence that leagues differ, but weak once you remember
that LEC was noticed first and tested second.

**What a caster can say:** "In 2026, LEC teams came back from 2k down more often than
anyone, about one game in five", is true. "A lead is worth less in the LEC" is a hypothesis
for 2027's data, not a finding.

## 3. Blue side: where does the edge come from?

Blue won **53.7%** of games (5,254 of 9,786; 52.7–54.7%). That is about 360 more blue wins
than a coin would give. No league differs from that rate by more than chance (χ² = 16.1 on
17 degrees of freedom, p = 0.51, the 18 leagues with 250+ games), so it is one effect, not
a few leagues.

**Most of it is built in the first 15 minutes:**

- Blue is ahead at 15 in **52.8%** of games, by **+291 gold** on average (229 to 354).
- In games that are even at 15 (within 500 gold, 1,402 games), blue wins **49.5%**
  (46.9–52.1%): no measurable edge once the gold is level.
- With gold, XP, CS and kills all level at 15, the model puts blue at **51.6%** (50.4–52.9%):
  a small edge after 15 minutes may exist, but it is a third or less of the total.

**One early objective goes the other way:** red took **first dragon in 60.0%** of games
(blue in 39.9%; a handful had none). Blue's early gold edge comes in spite of that.

## 4. What is first dragon worth, in gold?

Fitting win against gold at 15, first dragon and first blood together, then dividing each
objective's weight by gold's:

| | In gold at 15 | 95% interval |
|---|---|---|
| **First dragon** | **about +1,170 gold** | 970 to 1,370 (bootstrap, 1,000 resamples) |
| First blood | about −380 gold | −560 to −190 |

At the same gold lead, the team with first dragon is about as well off as a team with
1,170 more gold and no dragon. In the 1,402 games that were even at 15, the first-dragon team
won **55.3%** (52.7–57.9%).

Three warnings before quoting it:

- **The file doesn't say when the first dragon died.** It spawns at 5:00 and is usually
  taken well before 15:00, but in the games where it falls later, it is part of what
  happened after 15, not the state at 15.

- **First dragon carries the dragons after it.** The first is the start of a soul race, and
  the number includes whatever the later dragons are worth. It says what having taken the
  first dragon is associated with, not what one dragon buff does.
- **First blood comes out negative, which is not "first blood is bad".** First blood is
  already *in* the gold: it pays a bounty. At the *same* gold lead, the team that drew first
  blood got more of its lead from one kill and less from farm and plates, and the data says
  that kind of lead holds slightly worse. That's an association in observational data, not a
  reason to give up first blood.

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
| Picks the winner | 74.9% | | 53.9% |

The simpler model wins: with four closely related inputs, the trees found nothing a straight
line missed. The choice was made
on validation patches inside the training data, before these test scores were computed.

![Calibration on held-out patches](docs/img/s18-calibration.png)

**Is "72%" really 72%?** Mostly. Of the 10 probability bins, the observed blue win rate falls
inside the 95% interval around its prediction in 9. The exception is the 30–40% bin
(predicted 35.1%, observed 28.4% in 211 games, interval 22.8–34.9%); with 10 bins, about one
miss in two runs is expected by chance. On air: "the model says 72%" is a fair number to
quote; "the model says 72.4%" is false precision.

**What the model can't see:** the draft, the scaling of the two compositions, who is on the
map at 15:00, dragon soul, objective timers, and team quality. It is the state of the game at
15, not a preview of the next 15 minutes.

## Limits

- **One year, no team strength.** A team that is better is more often ahead at 15 *and* more
  often wins from any position; some of "a lead is worth X" is really "good teams get leads".
  A model with team ratings would separate the two.
- **Observational data.** Every "worth" above is an association across thousands of games,
  not the effect of a play. Nothing here says what a team *should* do.
- **Mostly not the top leagues.** LPL, LCK, LEC, LCS, LCP and CBLOL together are 2,442 of the
  9,966 games (24.5%); the rest are regional, academy and tier-2 leagues. The international
  events (Worlds, MSI, First Stand, the Esports World Cup) are 458 games. The rates above are
  for pro League as a whole, not for the top level.
- **League codes are Oracle's Elixir's.** Short ones (HLL, LIT, CD, EM, ...) are used as the
  file has them.

## Reproduce it

```bash
uv sync
docker compose up -d --wait postgres
uv run rift-analytics migrate
uv run rift-analytics load data/raw/2026_LoL_esports_match_data_from_OraclesElixir.csv
uv run rift-analytics train --out models --json docs/results/model-s18.json
uv run python scripts/analysis_s18.py --json docs/results/analysis-s18.json --img docs/img
```

The CSV comes from <https://oracleselixir.com/tools/downloads> (`uv run rift-analytics
fetch 2026` tries Google Drive; download it by hand if Drive reports its quota). Oracle's
Elixir updates the file every six hours, so a later download has more games and slightly
different numbers; the results files record the date range used.
