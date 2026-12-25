# The schema and the loader

Moved from the [README](../README.md#architecture), which has the short version.

## The schema

```mermaid
erDiagram
    fact_game }o--|| dim_team : "team_key, opponent_team_key"
    fact_game }o--|| dim_league : league_key
    fact_game }o--o| dim_patch : patch_key
    fact_game }o--o| dim_champion : "ban1..ban5_champion_key"
    fact_player_game }o--|| fact_game : "gameid, side"
    fact_player_game }o--o| dim_player : player_key
    fact_player_game }o--|| dim_team : team_key
    fact_player_game }o--|| dim_champion : champion_key

    fact_game {
        text gameid PK
        text side PK "Blue or Red"
        bool result
        int golddiffat15
        int dragons
        int towers
        timestamp game_date
    }
    fact_player_game {
        text gameid PK
        smallint participantid PK "1-10"
        text position "top jng mid bot sup"
        int kills
        int golddiffat15
    }
    dim_team {
        int team_key PK
        text team_id UK
        text team_name
        timestamp last_seen
    }
    dim_player {
        int player_key PK
        text player_id UK
        text player_name
        timestamp last_seen
    }
    dim_patch {
        int patch_key PK
        text patch UK
        smallint major
        smallint minor
    }
    dim_league {
        int league_key PK
        text league_name UK
    }
    dim_champion {
        int champion_key PK
        text champion_name UK
    }
```

- **`fact_game`**: one row per team per game (grain: `gameid` + `side`). Both teams of a
  game are rows, so "blue-side win rate" or "a team's games" is a filter, not a `CASE` over
  `blue_*` and `red_*` columns. It holds the team's end-of-game stats (kills, objectives,
  gold, vision), its 10- and 15-minute state (gold, XP and CS, and their differences
  against the opponent) and its five bans.
- **`fact_player_game`**: one row per player per game (grain: `gameid` + `participantid`),
  with a foreign key to its team's `fact_game` row.
- **Dimensions**: an integer surrogate key plus the source's own id as a unique natural
  key, so a reload finds the existing row.

The tables are SQLAlchemy Core tables in
[`src/rift_analytics/schema.py`](../src/rift_analytics/schema.py). The Alembic migration in
`src/rift_analytics/migrations/` creates them, and a test checks the two agree.

## The input files

Oracle's Elixir publishes one CSV per year of professional games from many leagues, 12 rows
per game: one per player (`participantid` 1-10) and one per team (100 for blue, 200 for
red). Since 2024 the files stop at 15 minutes; earlier years also have 20- and 25-minute
columns, which this schema doesn't load. About one game in ten is `partial`: it lacks the
timeline columns and sometimes player ids.

## How a load works

1. **Read** ([`etl.read_csv`](../src/rift_analytics/etl.py)): only the columns the schema
   uses. Ids, names and the patch are read as text, because as a number patch `14.10` would
   become `14.1` and sort before `14.2`. A file without one of the 12 required columns is
   refused; any missing metric column loads as null and is listed in the output.
2. **Validate and split** (`etl.prepare`, no database needed): rows without a `gameid`
   are dropped, and a repeated `gameid` + `participantid` keeps its last row. A game loads
   only with exactly one blue and one red team row, two different teams, a league and a
   date; any other game is dropped whole and counted under its reason. Player rows need a
   position, a whole participant id from 1 to 10 and a champion; each one that fails is
   dropped and counted, so a loaded game can have fewer than 10 players (the output counts
   those games). Oracle's Elixir's "unknown player" placeholder counts as no name, so
   unknown players don't merge into one.
3. **Load** (`etl.load`), in one transaction: insert new dimension values, update team and
   player names, delete the facts of every game in the file, the dropped ones included
   (the player rows go with them, `ON DELETE CASCADE`), and `COPY` the valid ones in again.
   A load that fails rolls back completely.
