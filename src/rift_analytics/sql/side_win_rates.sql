-- Blue-side win rate per league, plus one row for all leagues (GROUPING SETS), with a 95%
-- Wilson score interval: with a few dozen games a league's rate can sit far from 50% by
-- chance, and the interval shows how far.
with blue as (
    select l.league_name, f.result::int as blue_won
    from fact_game as f
    join dim_league as l using (league_key)
    where f.side = 'Blue' and f.result is not null  -- a game without a result has no winner
),
per_group as (
    select
        grouping(league_name) = 1 as is_total,
        coalesce(league_name, 'All leagues') as league,
        count(*) as games,
        count(*)::numeric as n,  -- numeric, so the interval below stays numeric
        sum(blue_won) as blue_wins,
        avg(blue_won::numeric) as p
    from blue
    group by grouping sets ((league_name), ())
    having count(*) > 0  -- no games, no total row (and no division by zero)
)
select
    league,
    games,
    blue_wins,
    round(p, 4) as blue_win_rate,
    round(w.centre - w.half, 4) as ci95_low,
    round(w.centre + w.half, 4) as ci95_high
from per_group
cross join lateral (
    -- Wilson score interval, z = 1.96.
    select
        (p + 1.96 ^ 2 / (2 * n)) / (1 + 1.96 ^ 2 / n) as centre,
        1.96 * sqrt(p * (1 - p) / n + 1.96 ^ 2 / (4 * n ^ 2)) / (1 + 1.96 ^ 2 / n) as half
) as w
order by is_total, games desc, league;
