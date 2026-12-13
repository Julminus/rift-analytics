-- Champion pick, ban and win rates by patch, and each champion's presence rank on its patch.
--
-- A game is counted once, although fact_game has a row per team: rates are out of the
-- distinct games on the patch. A champion can be picked or banned at most once per game in
-- pro draft, so presence (picked or banned) is at most 1. Games without a patch are left out.
with games_per_patch as (
    select patch_key, count(distinct gameid) as games
    from fact_game
    where patch_key is not null
    group by patch_key
),
picks as (
    select f.patch_key, p.champion_key, count(*) as picks, sum(p.result::int) as wins,
           count(p.result) as decided  -- picks with a result: the win rate's denominator
    from fact_player_game as p
    join fact_game as f using (gameid, side)
    group by f.patch_key, p.champion_key
),
bans as (
    -- Each team row carries five ban columns; a VALUES list turns them into rows.
    select f.patch_key, b.champion_key, count(*) as bans
    from fact_game as f
    cross join lateral (
        values (f.ban1_champion_key), (f.ban2_champion_key), (f.ban3_champion_key),
               (f.ban4_champion_key), (f.ban5_champion_key)
    ) as b (champion_key)
    where b.champion_key is not null
    group by f.patch_key, b.champion_key
),
stats as (
    select patch_key, champion_key,
           coalesce(picks.picks, 0) as picks,
           coalesce(picks.wins, 0) as wins,
           coalesce(picks.decided, 0) as decided,
           coalesce(bans.bans, 0) as bans
    from picks
    full join bans using (patch_key, champion_key)
)
select
    d.patch,
    c.champion_name,
    g.games,
    s.picks,
    s.bans,
    round(s.picks::numeric / g.games, 4) as pick_rate,
    round(s.bans::numeric / g.games, 4) as ban_rate,
    round((s.picks + s.bans)::numeric / g.games, 4) as presence,
    round(s.wins::numeric / nullif(s.decided, 0), 4) as win_rate,  -- null if never picked in a game with a result
    rank() over (partition by s.patch_key order by s.picks + s.bans desc) as presence_rank
from stats as s
join games_per_patch as g using (patch_key)
join dim_patch as d using (patch_key)
join dim_champion as c using (champion_key)
order by d.major nulls last, d.minor nulls last, d.patch, presence_rank, c.champion_name;
