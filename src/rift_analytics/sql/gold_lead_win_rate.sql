-- How much is a 15-minute gold lead worth? Win rate by the team's gold difference at 15,
-- in 1,000-gold buckets that include their lower edge: [1000, 2000) holds +1,000 to +1,999,
-- [-2000, -1000) holds -2,000 to -1,001. The outer buckets are open: below -5,000 and
-- 5,000 or more. Each game with a result counts twice, once for each team. Every bucket is listed, an
-- empty one with 0 games and a null win rate, so a chart keeps the gaps.
with games as (
    select
        greatest(-6000, least(5000, floor(golddiffat15 / 1000.0)::int * 1000)) as bucket,
        result
    from fact_game
    where golddiffat15 is not null and result is not null
)
select
    case when b.bucket = -6000 then null else b.bucket end as gold_diff_15_from,
    case when b.bucket = 5000 then null else b.bucket + 1000 end as gold_diff_15_to,
    count(g.bucket) as team_games,  -- 0 for an empty bucket
    round(avg(g.result::int), 4) as win_rate
from generate_series(-6000, 5000, 1000) as b (bucket)
left join games as g using (bucket)
group by b.bucket
order by b.bucket;
