# SQL analytics

Moved from the [README](../README.md#architecture), which has the short version.

Five queries in [`src/rift_analytics/sql/`](../src/rift_analytics/sql/), each a plain `.sql`
file with its reasoning in comments, so it reads and runs on its own in `psql`.
`rift-analytics query <name>` prints one (`--csv out.csv` writes all rows), and each has a
test that recounts its output from the raw CSV in plain pandas, on the synthetic data and
on edge cases it never produces (a game without a patch, a 0 gold difference, a league
with no comeback, empty buckets, an empty database).

| Query | What it answers | SQL it shows |
|---|---|---|
| [`champion_patch`](../src/rift_analytics/sql/champion_patch.sql) | pick, ban and win rate and presence of each champion on each patch, ranked | CTEs, a `FULL JOIN`, bans unpivoted with `CROSS JOIN LATERAL (VALUES ...)`, `RANK() OVER (PARTITION BY patch)` |
| [`side_win_rates`](../src/rift_analytics/sql/side_win_rates.sql) | blue-side win rate per league and overall, with a 95% Wilson interval | `GROUPING SETS`, `GROUPING()`, a `LATERAL` computed column |
| [`team_early_game`](../src/rift_analytics/sql/team_early_game.sql) | each team's gold lead at 10 and 15, how often it's ahead, its win rate ahead and behind (the pooled "unknown team" key left out) | `FILTER (WHERE ...)` aggregates, `HAVING`, `PERCENT_RANK()` |
| [`comebacks`](../src/rift_analytics/sql/comebacks.sql) | each league's comeback rate from 1,500+ gold down at 15, and its comebacks ranked by deficit | a `LEFT JOIN` that keeps leagues with no comeback, `ROW_NUMBER()` |
| [`gold_lead_win_rate`](../src/rift_analytics/sql/gold_lead_win_rate.sql) | win rate by 15-minute gold difference in 1,000-gold buckets | bucketing with `floor`, open-ended outer buckets, `generate_series` so empty buckets are listed |

```text
$ uv run rift-analytics query side_win_rates     # on the 2026 file (44 leagues; 4 shown)
     league  games  blue_wins  blue_win_rate  ci95_low  ci95_high
        LPL    674        350         0.5193    0.4816     0.5568
        LCK    502        283         0.5637    0.5200     0.6065
        LEC    383        218         0.5692    0.5192     0.6179
        ...
All leagues   9966       5337         0.5355    0.5257     0.5453
```

[`notebooks/eda.ipynb`](../notebooks/eda.ipynb) runs all five and charts four of them (side
intervals, win rate by gold lead, champion presence, team lead against win rate). Its saved
outputs come from the 2026 file, and its first cell checks what is loaded (it says so when
the data is synthetic); `make notebook` re-runs it on whatever the database holds.
