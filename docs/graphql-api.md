# The GraphQL API

Moved from the [README](../README.md#architecture), which has the short version.

`rift-analytics serve` (or `make serve`) starts it at `http://127.0.0.1:8000/graphql`; a
browser there gets Ariadne's GraphQL explorer, and `GET /health` reports the database and
the model. The schema is [`src/rift_analytics/schema.graphql`](../src/rift_analytics/schema.graphql),
written first and served as is (Ariadne binds resolvers to it).

![The GraphQL explorer: the newest Worlds game in the 2026 file and a prediction](img/s18-graphql.png)

```graphql
{
  games(first: 2, league: "LCK") {
    nodes { id date patch winner { name }
            blue { team { name } goldDiffAt15 bans { name }
                   players { position champion { name } player { name } } } }
    pageInfo { hasNextPage endCursor }
  }
  championMeta(patch: "14.10", first: 5) { nodes { champion { name } presence winRate } }
  predictWinProbability(input: {side: RED, goldDiff15: 2000, xpDiff15: 1000,
                               csDiff15: 10, killDiff15: 2}) { probability model }
  withTeams: predictWinProbability(input: {side: BLUE, goldDiff15: 0, xpDiff15: 0,
      csDiff15: 0, killDiff15: 0, blueTeam: "oe:team:ce499dea30cfce118f4fe85da0227e8",
      redTeam: "oe:team:50f58982d91a36557ec8aec52ab014f"}) { probability model eloDiff }
  t1: team(id: "oe:team:ce499dea30cfce118f4fe85da0227e8") {
    name elo { rating games rated asOf } }
}
```

The league and team ids above are from the 2026 file, and patch 14.10 from the synthetic one
(2026's are 16.01 to 16.23). On the synthetic file the whole query fails (`data` is null:
"unknown team ..."); there, use `league: "FXL North"` and team ids such as `fx:team:002` and
`fx:team:006`.

- **No N+1 queries.** Each request gets its own DataLoaders (teams, players, champions,
  leagues, patches, a game's two sides, a side's players, and a team's or a player's own
  games, paged with `row_number()` per owner), so nested fields are fetched in batches.
  Tests count the statements: a page of 2, 20 or 60 games with their teams, bans, players
  and champions costs at most 10 SELECTs, and 2 or 30 teams with their games cost the same.
- **A row budget per request.** Each query is charged, before it runs, the rows its keys
  and page size can return (100 for the aggregates, `championMeta` and `patches`); the
  query that would take a request past 20,000 rows is refused with "query too large" and
  doesn't run, though parts that ran before it may still return data. That bounds deep
  nesting and aliased lists, which GraphQL otherwise allows; `teams(first: 100) { games(first:
  100) }` (10,201 rows) fits. It doesn't bound aliases of the cheapest fields: each
  `team(id:)` or `player(id:)` costs 1 row but is a statement of its own, and
  `predictWinProbability` costs no rows (2,000 aliases in one 216 KB request took 3.2 s, during
  which that worker answered nothing else). Put a request-size or rate limit in front before
  exposing the API publicly.
- **Errors don't leak.** Errors from the API's own checks (a bad cursor, no model, a query
  too large) reach the client as written; a database error is logged and reported as
  "internal error", without its SQL, parameters or connection details. `/health` answers
  503 when the database is down; opening a connection and waiting for a free one each time
  out after 5 s, and a query after 10 s.
- **Cursor pagination** on every list (`first`, at most 100, and `after`). The cursor is an
  opaque offset: simple, but a load between two page requests can shift rows; keyset
  cursors would avoid that.
- **`championMeta` runs the same SQL** as the analyses
  ([`champion_patch.sql`](../src/rift_analytics/sql/champion_patch.sql)), filtered to one patch.
  The filter sits outside the query's window function, so it computes every patch and
  keeps one; fine at this size, and the first thing to cache.
- **`predictWinProbability`** uses the model `rift-analytics train` saved (`models/`, or
  `RIFT_MODEL_PATH`); without one, that field returns an error and the rest of the API works.
  Given `blueTeam` and `redTeam` (team ids, as `team(id:)` takes them), it uses the
  team-strength model and the two teams' ratings, and returns their difference as `eloDiff`;
  without them it answers as before. On the 2026 model, T1 on blue against Gen.G (the
  `withTeams` query above) with every 15-minute difference even gets 41.0% (Elo gap −103),
  where the team-blind model says 51.9%
  ([`predict-s18-teams.json`](results/predict-s18-teams.json)). An unknown team, a team with fewer than 10 games,
  one id without the other or the same team twice is an error. The ratings are frozen when
  the model is trained: games loaded later count only after the next `train`.
- **`Team.elo`** shows a team's frozen rating: `rating`, `games` (with a result),
  `rated` (at least the 10 games a prediction needs) and `asOf` (the last game the ratings
  include); null without a team-strength model or for a team with no game in it (one first
  loaded after training, say). It is read
  from the loaded model, not the database, so it costs nothing from the row budget. On the
  2026 model T1 is 1,637.28 after 178 games and Gen.G 1,740.29 after 148, as of
  6 December ([`predict-s18-teams.json`](results/predict-s18-teams.json)). The saved
  `win15_elo.json` also holds each team's name (the one on its latest game), so it reads
  on its own.
- **Async all the way down:** SQLAlchemy's async engine on psycopg 3. On Windows, `serve`
  gives uvicorn a selector event loop, which psycopg's async mode needs.
- The API needs the `[api]` extra (`uv sync` installs it with the dev tools). Redis caching,
  listed as optional in the plan, is not built.
