-- Comebacks: games won by a team that was at least 1,500 gold behind at 15 minutes.
--
-- Window functions do two jobs: each league's comeback rate (wins / games among the teams
-- that were that far behind), and a rank of each league's comebacks by the size of the
-- deficit. Only games with timeline data.
with behind as (
    select
        f.gameid, f.game_date, l.league_name, t.team_name, o.team_name as opponent_name,
        f.golddiffat15, f.result, f.game_length_s
    from fact_game as f
    join dim_league as l using (league_key)
    join dim_team as t on t.team_key = f.team_key
    join dim_team as o on o.team_key = f.opponent_team_key
    where f.golddiffat15 <= -1500
),
rated as (
    select
        *,
        count(*) over (partition by league_name) as league_games_behind,
        round(avg(result::int) over (partition by league_name), 4) as league_comeback_rate
    from behind
)
select
    league_name,
    league_games_behind,
    league_comeback_rate,
    row_number() over (partition by league_name order by golddiffat15, game_date, gameid) as deficit_rank,
    gameid,
    game_date,
    team_name as winner,
    opponent_name as loser,
    golddiffat15 as gold_diff_15,
    game_length_s
from rated
where result
order by league_name, deficit_rank;
