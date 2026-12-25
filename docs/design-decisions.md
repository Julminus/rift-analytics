# Design decisions, trade-offs and limits

Moved from the [README](../README.md#design-decisions-and-trade-offs), which has the short version.

## Design decisions and trade-offs

- **Delete and reinsert per game, not an upsert of every column.** Re-running a file gives
  the same rows. A corrected file also removes rows the source dropped, which an upsert
  would keep, and a game the corrected file breaks is removed rather than left at its old
  version. Games not in the file are untouched, so yearly files can be loaded in any
  order. The cost is rewriting a file's games on every run (8.80 s for 10,000).
- **Names come from the latest game.** `dim_team` and `dim_player` keep a `last_seen` date,
  and an update only applies when the incoming game is at least as recent. A game with no
  name for the team keeps the name from an earlier game. Loading 2025
  after 2026 doesn't rename a team back to its old name. It is a type-1 dimension: the old
  name isn't kept.
- **A row without a source id is keyed by its name** (`name:<teamname>`). That keeps
  partial games. If the same player later gets an id, they become two `dim_player` rows.
  A player row with neither id nor name loads with a null `player_key`.
- **Bans are five foreign-key columns on `fact_game`**, not a bridge table: a game has at
  most five per team and nothing else describes a ban. Ban rates unpivot them with a
  `VALUES` list, as
  [`champion_patch.sql`](../src/rift_analytics/sql/champion_patch.sql) does.
- **`COPY`, through the same connection as the transaction.** psycopg's `executemany` sent
  100,000 player rows as 100,000 statements. `COPY` streams them (17.37 s → 8.59 s). The
  values are converted to nullable integer types first, because `COPY` rejects `12.0` for an
  integer column, which a plain pandas `map` produces once a value is missing.
- **The tests use real Postgres.** The loader relies on `ON CONFLICT`, `COPY`, `CASCADE` and
  CHECK constraints, which SQLite would only imitate. CI starts a Postgres 17 service and
  sets `RIFT_REQUIRE_POSTGRES=1`, so a broken database fails the build instead of skipping
  the tests.
- **The migrations ship inside the package**, so `rift-analytics migrate` works from an
  installed wheel or the Docker image without the source tree.

## Limits

- A `gameid` is trusted to name one game. Two different games with the same id, in one
  file or across years, overwrite each other without a warning.
- `dim_patch` keeps the patch as published: `14.1` and `14.01` would be two rows, and a
  patch that isn't `N.N` (such as `25.S1.1`) gets null `major` and `minor`, so it doesn't
  sort with the others. Both extracts used here only have `N.NN` patches.
- A team row with no team id and the name "unknown team" is kept, as one team keyed
  `name:unknown team`: dropping it would lose the whole game. Filter that key out of team
  statistics.
- A repeated `gameid` + `participantid` keeps its last copy before any check, so an
  invalid last copy replaces a valid earlier one (the last copy is taken as the
  correction).
- One real year loaded so far (2026; the 2025 file was only read from its CSV, for the model
  and LEC tests). Its load dropped nothing, so the [loader's drop rules](schema-and-loader.md#how-a-load-works) are tested only on
  synthetic and hand-made edge cases.
