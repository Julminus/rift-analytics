-- How much is a 15-minute gold lead worth? Win rate by the team's gold difference at 15,
-- in 1,000-gold buckets that include their lower edge: [1000, 2000) holds +1,000 to +1,999,
-- [-2000, -1000) holds -2,000 to -1,001. The outer buckets are open: below -5,000 and
-- 5,000 or more. Each game counts twice, once for each team.
select
    case when bucket = -6000 then null else bucket end as gold_diff_15_from,
    case when bucket = 5000 then null else bucket + 1000 end as gold_diff_15_to,
    count(*) as team_games,
    round(avg(result::int), 4) as win_rate
from (
    select
        greatest(-6000, least(5000, floor(golddiffat15 / 1000.0)::int * 1000)) as bucket,
        result
    from fact_game
    where golddiffat15 is not null
) as b
group by bucket
order by bucket;
