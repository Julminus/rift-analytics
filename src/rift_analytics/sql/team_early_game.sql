-- Each team's early-game profile: its average gold difference at 10 and 15 minutes, how
-- often it is ahead at 15, its win rate when ahead and when behind, and where its average
-- 15-minute lead ranks among teams (percent_rank: 0 = lowest, 1 = highest).
--
-- Only games with timeline data (data_completeness = 'complete'); teams with fewer than 5
-- such games are left out, and so is the 'unknown team' key, which pools unrelated teams.
-- A gold difference of exactly 0 counts as neither ahead nor behind. `games` and the gold
-- columns count every such game; the win rates skip a game without a result.
with games as (
    select f.team_key, f.result, f.golddiffat10, f.golddiffat15
    from fact_game as f
    join dim_team as t using (team_key)
    where f.data_completeness = 'complete'
      and f.golddiffat15 is not null
      and lower(t.team_id) <> 'name:unknown team'
),
profile as (
    select
        team_key,
        count(*) as games,
        round(avg(golddiffat10)) as avg_gold_diff_10,
        round(avg(golddiffat15)) as avg_gold_diff_15,
        round(avg((golddiffat15 > 0)::int), 4) as ahead_at_15_rate,
        round(avg(result::int), 4) as win_rate,
        round(avg(result::int) filter (where golddiffat15 > 0), 4) as win_rate_when_ahead,
        round(avg(result::int) filter (where golddiffat15 < 0), 4) as win_rate_when_behind
    from games
    group by team_key
    having count(*) >= 5
)
select
    t.team_name,
    p.games,
    p.avg_gold_diff_10,
    p.avg_gold_diff_15,
    p.ahead_at_15_rate,
    p.win_rate,
    p.win_rate_when_ahead,
    p.win_rate_when_behind,
    round(percent_rank() over (order by p.avg_gold_diff_15)::numeric, 4) as gold_15_percentile
from profile as p
join dim_team as t using (team_key)
order by p.avg_gold_diff_15 desc, t.team_name;
