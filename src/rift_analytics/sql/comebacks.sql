-- Comebacks: games won by a team that was at least 1,500 gold behind at 15 minutes.
--
-- Every league with a game that far behind gets its comeback rate (wins / team-games that
-- far behind), followed by its comebacks ranked by the size of the deficit. The LEFT JOIN
-- keeps a league with no comeback as one row with null comeback columns, so its 0% rate is
-- still reported. Only games with timeline data and a result.
with behind as (
    select
        f.gameid, f.game_date, l.league_name, t.team_name, o.team_name as opponent_name,
        f.golddiffat15, f.result, f.game_length_s
    from fact_game as f
    join dim_league as l using (league_key)
    join dim_team as t on t.team_key = f.team_key
    join dim_team as o on o.team_key = f.opponent_team_key
    where f.golddiffat15 <= -1500 and f.result is not null
),
league_rates as (
    select
        league_name,
        count(*) as league_games_behind,
        round(avg(result::int), 4) as league_comeback_rate
    from behind
    group by league_name
),
comebacks as (
    select
        *,
        row_number() over (partition by league_name order by golddiffat15, game_date, gameid) as deficit_rank
    from behind
    where result
)
select
    r.league_name,
    r.league_games_behind,
    r.league_comeback_rate,
    c.deficit_rank,
    c.gameid,
    c.game_date,
    c.team_name as winner,
    c.opponent_name as loser,
    c.golddiffat15 as gold_diff_15,
    c.game_length_s
from league_rates as r
left join comebacks as c using (league_name)
order by r.league_name, c.deficit_rank;
