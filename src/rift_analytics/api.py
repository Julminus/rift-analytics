"""The GraphQL API: FastAPI + Ariadne (schema first, `schema.graphql`), on the star schema.

- Every request gets its own DataLoaders, so a query for 20 games with their teams,
  players and champions makes a fixed number of SQL statements, not one per game or per
  player (the N+1 problem); a team's or player's own games are batched the same way.
  `tests/test_api.py` counts them.
- Every request has a budget of rows it may read (MAX_ROWS), charged before each query from
  its keys and page size (a fixed MAX_PAGE for the fields that aggregate), so one deeply
  nested or aliased query can't read the database whole. The query that would cross the
  budget is refused with "query too large" and doesn't run; parts of the request that ran
  before it may still return data.
- Errors from our own code (a bad cursor, a missing model, a query too large) reach the
  client as written; anything else (a database error) is logged and reported as "internal
  error", so SQL, parameters and connection details never leave the server.
- Lists use cursors (`first`/`after`). A cursor is an opaque, base64-encoded offset: simple
  and stable while the data doesn't change between pages. A load between two page requests
  can shift rows; keyset cursors would avoid that, at the cost of one cursor format per sort.
- `predictWinProbability` uses the model `rift-analytics train` saved (RIFT_MODEL_PATH,
  default models/win15.joblib); without it, that field returns an error and the rest works.
  Given both teams, it uses the team-strength model saved beside it (win15_elo.joblib) and
  the teams' Elo ratings as of training (win15_elo.json); `Team.elo` shows a team's,
  from memory, so it costs nothing from the row budget.
- `GET /health` reports whether the database answers and whether the model is loaded.
"""

from __future__ import annotations

import base64
import json
import logging
import os
from collections import defaultdict
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from importlib.resources import files
from pathlib import Path
from typing import Any

import joblib
from aiodataloader import DataLoader
from ariadne import (
    EnumType,
    ObjectType,
    QueryType,
    ScalarType,
    format_error,
    make_executable_schema,
)
from ariadne.asgi import GraphQL
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from graphql import GraphQLError
from sqlalchemy import Row, Select, func, select, text, tuple_
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from rift_analytics import analytics, db, model
from rift_analytics.schema import (
    dim_champion,
    dim_league,
    dim_patch,
    dim_player,
    dim_team,
    fact_game,
    fact_player_game,
)

MAX_PAGE = 100
MAX_ROWS = 20_000  # teams(first: 100) { games(first: 100) } costs 10,201
DEFAULT_MODEL = Path("models/win15.joblib")
SIDES = EnumType("Side", {"BLUE": "Blue", "RED": "Red"})
log = logging.getLogger(__name__)


@dataclass
class Budget:
    """The rows one request may still read; a query is charged before it runs."""

    left: int = field(default_factory=lambda: MAX_ROWS)

    def spend(self, rows: int) -> None:
        self.left -= rows
        if self.left < 0:
            raise GraphQLError(
                f"query too large: it would read more than {MAX_ROWS:,} rows; "
                "ask for fewer items (a smaller `first`) or fewer nested lists"
            )


# ---------------------------------------------------------------- pagination


def _cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(f"offset:{offset}".encode()).decode()


def _offset(after: str | None) -> int:
    if after is None:
        return 0
    try:
        kind, _, n = base64.urlsafe_b64decode(after.encode()).decode().partition(":")
        # ASCII digits only ('²'.isdigit() is True), and short enough for a bigint.
        if kind != "offset" or not (n.isascii() and n.isdigit() and len(n) < 12):
            raise ValueError
    except ValueError as exc:  # binascii.Error and UnicodeDecodeError are ValueErrors
        raise GraphQLError(f"invalid cursor {after!r}") from exc
    return int(n) + 1


def _first(first: int) -> int:
    if not 1 <= first <= MAX_PAGE:
        raise GraphQLError(f"first must be between 1 and {MAX_PAGE}, not {first}")
    return first


def _page_info(rows: list[Any], start: int, n: int) -> tuple[list[Any], dict[str, Any]]:
    """The page, and its pageInfo: one row more than asked for means there is a next page."""
    end = _cursor(start + min(len(rows), n) - 1) if rows else None
    return rows[:n], {"hasNextPage": len(rows) > n, "endCursor": end}


async def _page(
    loaders: Loaders, stmt: Select[Any], first: int, after: str | None
) -> tuple[list[Row[Any]], dict[str, Any]]:
    """One page of an ordered select."""
    start, n = _offset(after), _first(first)
    loaders.budget.spend(n + 1)
    async with loaders.engine.connect() as conn:
        rows = list((await conn.execute(stmt.offset(start).limit(n + 1))).all())
    return _page_info(rows, start, n)


# ---------------------------------------------------------------- loaders


def _loader(
    fetch: Callable[[list[Any]], Awaitable[dict[Any, Any]]], default: Any = None
) -> DataLoader[Any, Any]:
    """A DataLoader from a function that fetches many keys in one query."""

    async def batch(keys: list[Any]) -> list[Any]:
        found = await fetch(keys)
        return [found.get(k, default) for k in keys]

    return DataLoader(batch)


@dataclass
class Loaders:
    """One per request, so nothing is cached between requests."""

    engine: AsyncEngine
    budget: Budget = field(default_factory=Budget)
    team: DataLoader[Any, Any] = field(init=False)
    player: DataLoader[Any, Any] = field(init=False)
    champion: DataLoader[Any, Any] = field(init=False)
    league: DataLoader[Any, Any] = field(init=False)
    patch: DataLoader[Any, Any] = field(init=False)
    record: DataLoader[Any, Any] = field(init=False)
    sides: DataLoader[Any, Any] = field(init=False)
    players_of_side: DataLoader[Any, Any] = field(init=False)
    team_games: DataLoader[Any, Any] = field(init=False)
    player_games: DataLoader[Any, Any] = field(init=False)

    def __post_init__(self) -> None:
        self.team = _loader(self._by_key(dim_team, "team_key"))
        self.player = _loader(self._by_key(dim_player, "player_key"))
        self.champion = _loader(self._by_key(dim_champion, "champion_key"))
        self.league = _loader(self._by_key(dim_league, "league_key"))
        self.patch = _loader(self._by_key(dim_patch, "patch_key"))
        self.record = _loader(self._records, default={"games": 0, "wins": 0})
        self.sides = _loader(self._sides, default=[])
        self.players_of_side = _loader(self._players_of_side, default=[])
        self.team_games = _loader(self._team_games, default=[])
        self.player_games = _loader(self._player_games, default=[])

    async def _all(self, stmt: Any) -> list[Any]:
        async with self.engine.connect() as conn:
            return list((await conn.execute(stmt)).all())

    def _by_key(self, table: Any, key: str) -> Callable[[list[Any]], Awaitable[dict[Any, Any]]]:
        async def fetch(keys: list[Any]) -> dict[Any, Any]:
            self.budget.spend(len(keys))
            rows = await self._all(select(table).where(table.c[key].in_(keys)))
            return {r._mapping[key]: r._mapping for r in rows}

        return fetch

    async def _records(self, keys: list[int]) -> dict[int, dict[str, int]]:
        self.budget.spend(len(keys))
        stmt = (
            # games with a result: one without has no winner, so it can't count in winRate
            select(
                fact_game.c.team_key,
                func.count(fact_game.c.result),
                func.count().filter(fact_game.c.result),
            )
            .where(fact_game.c.team_key.in_(keys))
            .group_by(fact_game.c.team_key)
        )
        return {r[0]: {"games": r[1], "wins": r[2]} for r in await self._all(stmt)}

    async def _sides(self, gameids: list[str]) -> dict[str, list[Any]]:
        self.budget.spend(2 * len(gameids))
        rows = await self._all(select(fact_game).where(fact_game.c.gameid.in_(gameids)))
        out: dict[str, list[Any]] = {}
        for r in sorted(rows, key=lambda r: r.side):  # Blue before Red
            out.setdefault(r.gameid, []).append(r._mapping)
        return out

    async def _players_of_side(
        self, keys: list[tuple[str, str]]
    ) -> dict[tuple[str, str], list[Any]]:
        self.budget.spend(5 * len(keys))
        stmt = (
            select(fact_player_game)
            .where(tuple_(fact_player_game.c.gameid, fact_player_game.c.side).in_(keys))
            .order_by(fact_player_game.c.participantid)
        )
        out: dict[tuple[str, str], list[Any]] = {}
        for r in await self._all(stmt):
            out.setdefault((r.gameid, r.side), []).append(r._mapping)
        return out

    async def _ranked_pages(
        self, keys: list[tuple[int, int, int]], owner: Any, query: Any, order: list[Any]
    ) -> dict[tuple[int, int, int], list[Any]]:
        """Pages of many owners' games in one query per page window: each owner's rows are
        numbered with row_number() over its own partition, and the window is cut by number.
        Keys are (owner key, start, n)."""
        out: dict[tuple[int, int, int], list[Any]] = {}
        windows: dict[tuple[int, int], list[int]] = defaultdict(list)
        for key, start, n in keys:
            windows[(start, n)].append(key)
        for (start, n), owners in windows.items():
            self.budget.spend(len(owners) * (n + 1))
            rn = func.row_number().over(partition_by=owner, order_by=order).label("rn")
            ranked = query.add_columns(rn).where(owner.in_(owners)).subquery()
            stmt = (
                select(ranked)
                .where(ranked.c.rn > start, ranked.c.rn <= start + n + 1)
                .order_by(ranked.c[owner.name], ranked.c.rn)
            )
            for r in await self._all(stmt):
                out.setdefault((r._mapping[owner.name], start, n), []).append(r._mapping)
        return out

    async def _team_games(self, keys: list[tuple[int, int, int]]) -> dict[Any, list[Any]]:
        order = [fact_game.c.game_date.desc(), fact_game.c.gameid]
        return await self._ranked_pages(keys, fact_game.c.team_key, select(fact_game), order)

    async def _player_games(self, keys: list[tuple[int, int, int]]) -> dict[Any, list[Any]]:
        query = select(fact_player_game, fact_game.c.game_date).join(
            fact_game,
            (fact_game.c.gameid == fact_player_game.c.gameid)
            & (fact_game.c.side == fact_player_game.c.side),
        )
        order = [fact_game.c.game_date.desc(), fact_player_game.c.gameid]
        return await self._ranked_pages(keys, fact_player_game.c.player_key, query, order)


# ---------------------------------------------------------------- resolvers

query = QueryType()
team_type = ObjectType("Team")
player_type = ObjectType("Player")
game_type = ObjectType("Game")
team_game_type = ObjectType("TeamGame")
player_game_type = ObjectType("PlayerGame")
datetime_scalar = ScalarType("DateTime", serializer=lambda d: d.isoformat())


def _ctx(info: Any) -> tuple[AsyncEngine, Loaders]:
    ctx = info.context
    return ctx["engine"], ctx["loaders"]


def _team(row: Any) -> dict[str, Any]:
    return {
        "key": row["team_key"],
        "id": row["team_id"],
        "name": row["team_name"],
        "lastSeen": row["last_seen"],
    }


def _player(row: Any) -> dict[str, Any]:
    return {"key": row["player_key"], "id": row["player_id"], "name": row["player_name"]}


def _team_game(row: Any) -> dict[str, Any]:
    return {
        "row": row,
        "side": row["side"],
        "won": row["result"],
        "kills": row["kills"],
        "deaths": row["deaths"],
        "towers": row["towers"],
        "dragons": row["dragons"],
        "barons": row["barons"],
        "goldDiffAt10": row["golddiffat10"],
        "goldDiffAt15": row["golddiffat15"],
    }


def _player_game(row: Any) -> dict[str, Any]:
    return {
        "row": row,
        "side": row["side"],
        "participantId": row["participantid"],
        "position": row["position"],
        "won": row["result"],
        "kills": row["kills"],
        "deaths": row["deaths"],
        "assists": row["assists"],
        "goldDiffAt15": row["golddiffat15"],
    }


def _game(sides: list[Any]) -> dict[str, Any] | None:
    if len(sides) != 2:
        return None
    blue, red = sides
    return {
        "id": blue["gameid"],
        "date": blue["game_date"],
        "lengthSeconds": blue["game_length_s"],
        "row": blue,
        "blue": _team_game(blue),
        "red": _team_game(red),
    }


@query.field("teams")
async def resolve_teams(
    _: Any, info: Any, first: int, after: str | None = None, league: str | None = None
) -> dict[str, Any]:
    _engine, loaders = _ctx(info)
    stmt = select(dim_team).order_by(dim_team.c.team_name, dim_team.c.team_key)
    if league is not None:
        played = (
            select(fact_game.c.team_key)
            .join(dim_league, dim_league.c.league_key == fact_game.c.league_key)
            .where(dim_league.c.league_name == league)
        )
        stmt = stmt.where(dim_team.c.team_key.in_(played))
    rows, page = await _page(loaders, stmt, first, after)
    for r in rows:
        loaders.team.prime(r.team_key, r._mapping)
    return {"nodes": [_team(r._mapping) for r in rows], "pageInfo": page}


@query.field("team")
async def resolve_team(_: Any, info: Any, id: str) -> dict[str, Any] | None:
    engine, loaders = _ctx(info)
    loaders.budget.spend(1)
    async with engine.connect() as conn:
        row = (await conn.execute(select(dim_team).where(dim_team.c.team_id == id))).first()
    return _team(row._mapping) if row else None


@query.field("players")
async def resolve_players(
    _: Any, info: Any, first: int, after: str | None = None, search: str | None = None
) -> dict[str, Any]:
    _engine, loaders = _ctx(info)
    stmt = select(dim_player).order_by(dim_player.c.player_name, dim_player.c.player_key)
    if search:
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(dim_player.c.player_name.ilike(f"%{escaped}%", escape="\\"))
    rows, page = await _page(loaders, stmt, first, after)
    return {"nodes": [_player(r._mapping) for r in rows], "pageInfo": page}


@query.field("player")
async def resolve_player(_: Any, info: Any, id: str) -> dict[str, Any] | None:
    engine, loaders = _ctx(info)
    loaders.budget.spend(1)
    async with engine.connect() as conn:
        row = (await conn.execute(select(dim_player).where(dim_player.c.player_id == id))).first()
    return _player(row._mapping) if row else None


@query.field("games")
async def resolve_games(
    _: Any,
    info: Any,
    first: int,
    after: str | None = None,
    league: str | None = None,
    patch: str | None = None,
) -> dict[str, Any]:
    _engine, loaders = _ctx(info)
    stmt = (
        select(fact_game.c.gameid)
        .where(fact_game.c.side == "Blue")
        .order_by(fact_game.c.game_date.desc(), fact_game.c.gameid)
    )
    if league is not None:
        stmt = stmt.join(dim_league, dim_league.c.league_key == fact_game.c.league_key).where(
            dim_league.c.league_name == league
        )
    if patch is not None:
        stmt = stmt.join(dim_patch, dim_patch.c.patch_key == fact_game.c.patch_key).where(
            dim_patch.c.patch == patch
        )
    rows, page = await _page(loaders, stmt, first, after)
    sides = await loaders.sides.load_many([r.gameid for r in rows])
    return {"nodes": [g for s in sides if (g := _game(s))], "pageInfo": page}


@query.field("game")
async def resolve_game(_: Any, info: Any, id: str) -> dict[str, Any] | None:
    _engine, loaders = _ctx(info)
    return _game(await loaders.sides.load(id))


@query.field("patches")
async def resolve_patches(_: Any, info: Any) -> list[dict[str, Any]]:
    engine, loaders = _ctx(info)
    loaders.budget.spend(MAX_PAGE)  # an aggregate over every game
    stmt = (
        select(dim_patch.c.patch, func.count(func.distinct(fact_game.c.gameid)))
        .join(fact_game, fact_game.c.patch_key == dim_patch.c.patch_key)
        .group_by(dim_patch.c.patch_key)
        .order_by(
            func.percentile_cont(0.5).within_group(func.extract("epoch", fact_game.c.game_date)),
            dim_patch.c.patch,
        )
    )
    async with engine.connect() as conn:
        return [{"patch": p, "games": n} for p, n in (await conn.execute(stmt)).all()]


@query.field("championMeta")
async def resolve_champion_meta(
    _: Any, info: Any, patch: str, first: int, after: str | None = None
) -> dict[str, Any]:
    engine, loaders = _ctx(info)
    start, n = _offset(after), _first(first)
    loaders.budget.spend(MAX_PAGE)  # it computes every patch to return one
    # The same SQL the analyses run (src/rift_analytics/sql/champion_patch.sql), one patch of it.
    inner = analytics.sql("champion_patch").strip().rstrip(";")
    stmt = text(
        f"select * from ({inner}) as c where c.patch = :patch "  # our own SQL file, no input
        "order by c.presence_rank, c.champion_name offset :start limit :n"
    )
    async with engine.connect() as conn:
        rows = (
            (await conn.execute(stmt, {"patch": patch, "start": start, "n": n + 1}))
            .mappings()
            .all()
        )
    page, info_ = _page_info(list(rows), start, n)
    nodes = [
        {
            "champion": {"name": r["champion_name"]},
            "games": r["games"],
            "picks": r["picks"],
            "bans": r["bans"],
            "pickRate": float(r["pick_rate"]),
            "banRate": float(r["ban_rate"]),
            "presence": float(r["presence"]),
            "winRate": None if r["win_rate"] is None else float(r["win_rate"]),
            "presenceRank": r["presence_rank"],
        }
        for r in page
    ]
    return {"nodes": nodes, "pageInfo": info_}


@query.field("predictWinProbability")
async def resolve_predict(_: Any, info: Any, input: dict[str, Any]) -> dict[str, Any]:
    loaded = info.context["model"]
    if loaded is None:
        raise GraphQLError("no model is loaded; run `rift-analytics train` and restart the API")
    diffs = {
        "gold_diff_15": input["goldDiff15"],
        "xp_diff_15": input["xpDiff15"],
        "cs_diff_15": input["csDiff15"],
        "kill_diff_15": input["killDiff15"],
    }
    blue, red = input.get("blueTeam"), input.get("redTeam")
    if blue is None and red is None:
        p = model.win_probability(loaded.estimator, input["side"], diffs)
        return {
            "side": input["side"],
            "probability": round(p, 4),
            "model": loaded.meta["model"],
            "trainedOnPatches": loaded.meta["trained_on_patches"],
            "eloDiff": None,
        }
    if blue is None or red is None:
        raise GraphQLError("give both blueTeam and redTeam, or neither")
    if blue == red:
        raise GraphQLError("blueTeam and redTeam must be different teams")
    if loaded.elo_estimator is None or loaded.elo_meta is None:
        raise GraphQLError(
            "the loaded model has no team-strength variant; run `rift-analytics train` and "
            "restart the API, or leave out blueTeam and redTeam"
        )
    meta = loaded.elo_meta
    for team in (blue, red):
        rated = meta["teams"].get(team)
        if rated is None:
            raise GraphQLError(f"unknown team {team!r}: it has no games the model was trained on")
        if rated["games"] < meta["min_prior_games"]:
            raise GraphQLError(
                f"team {team!r} has {rated['games']} games; its rating needs at least "
                f"{meta['min_prior_games']} (leave out blueTeam and redTeam to predict without it)"
            )
    blue_minus_red = meta["teams"][blue]["rating"] - meta["teams"][red]["rating"]
    elo_diff = blue_minus_red if input["side"] == "Blue" else -blue_minus_red
    p = model.win_probability(
        loaded.elo_estimator, input["side"], diffs | {"elo_diff": elo_diff}, model.ELO_FEATURES
    )
    return {
        "side": input["side"],
        "probability": round(p, 4),
        "model": meta["model"],
        "trainedOnPatches": meta["trained_on_patches"],
        "eloDiff": round(elo_diff, 2),
    }


@team_type.field("record")
async def resolve_record(team: dict[str, Any], info: Any) -> dict[str, Any]:
    r = await _ctx(info)[1].record.load(team["key"])
    return {**r, "winRate": round(r["wins"] / r["games"], 4) if r["games"] else None}


@team_type.field("elo")
def resolve_team_elo(team: dict[str, Any], info: Any) -> dict[str, Any] | None:
    """From the loaded team-strength model's ratings, in memory: no query, nothing charged."""
    loaded = info.context["model"]
    meta = loaded.elo_meta if loaded is not None else None
    if meta is None or (rating := meta["teams"].get(team["id"])) is None:
        return None
    return {
        "rating": rating["rating"],
        "games": rating["games"],
        "rated": rating["games"] >= meta["min_prior_games"],
        "asOf": datetime.fromisoformat(meta["ratings_after"]),
    }


@team_type.field("games")
async def resolve_team_games(
    team: dict[str, Any], info: Any, first: int, after: str | None = None
) -> dict[str, Any]:
    start, n = _offset(after), _first(first)
    rows = await _ctx(info)[1].team_games.load((team["key"], start, n))
    page, page_info = _page_info(rows, start, n)
    return {"nodes": [_team_game(r) for r in page], "pageInfo": page_info}


@player_type.field("games")
async def resolve_player_games(
    player: dict[str, Any], info: Any, first: int, after: str | None = None
) -> dict[str, Any]:
    start, n = _offset(after), _first(first)
    rows = await _ctx(info)[1].player_games.load((player["key"], start, n))
    page, page_info = _page_info(rows, start, n)
    return {"nodes": [_player_game(r) for r in page], "pageInfo": page_info}


@game_type.field("league")
async def resolve_game_league(game: dict[str, Any], info: Any) -> str:
    return str((await _ctx(info)[1].league.load(game["row"]["league_key"]))["league_name"])


@game_type.field("patch")
async def resolve_game_patch(game: dict[str, Any], info: Any) -> str | None:
    key = game["row"]["patch_key"]
    return None if key is None else str((await _ctx(info)[1].patch.load(key))["patch"])


@game_type.field("winner")
async def resolve_winner(game: dict[str, Any], info: Any) -> dict[str, Any] | None:
    """The side whose result is a win; null if the source has no result for either."""
    won = [s for s in (game["blue"], game["red"]) if s["won"] is True]
    return _team(await _ctx(info)[1].team.load(won[0]["row"]["team_key"])) if won else None


@team_game_type.field("game")
async def resolve_team_game_game(tg: dict[str, Any], info: Any) -> dict[str, Any] | None:
    return _game(await _ctx(info)[1].sides.load(tg["row"]["gameid"]))


@team_game_type.field("team")
async def resolve_team_game_team(tg: dict[str, Any], info: Any) -> dict[str, Any]:
    return _team(await _ctx(info)[1].team.load(tg["row"]["team_key"]))


@team_game_type.field("opponent")
async def resolve_opponent(tg: dict[str, Any], info: Any) -> dict[str, Any]:
    return _team(await _ctx(info)[1].team.load(tg["row"]["opponent_team_key"]))


@team_game_type.field("bans")
async def resolve_bans(tg: dict[str, Any], info: Any) -> list[dict[str, str]]:
    keys = [tg["row"][f"ban{i}_champion_key"] for i in range(1, 6)]
    rows = await _ctx(info)[1].champion.load_many([k for k in keys if k is not None])
    return [{"name": r["champion_name"]} for r in rows]


@team_game_type.field("players")
async def resolve_side_players(tg: dict[str, Any], info: Any) -> list[dict[str, Any]]:
    rows = await _ctx(info)[1].players_of_side.load((tg["row"]["gameid"], tg["row"]["side"]))
    return [_player_game(r) for r in rows]


@player_game_type.field("game")
async def resolve_player_game_game(pg: dict[str, Any], info: Any) -> dict[str, Any] | None:
    return _game(await _ctx(info)[1].sides.load(pg["row"]["gameid"]))


@player_game_type.field("player")
async def resolve_player_game_player(pg: dict[str, Any], info: Any) -> dict[str, Any] | None:
    key = pg["row"]["player_key"]
    return None if key is None else _player(await _ctx(info)[1].player.load(key))


@player_game_type.field("champion")
async def resolve_champion(pg: dict[str, Any], info: Any) -> dict[str, str]:
    row = await _ctx(info)[1].champion.load(pg["row"]["champion_key"])
    return {"name": row["champion_name"]}


# ---------------------------------------------------------------- the app


def _format_error(error: GraphQLError, debug: bool = False) -> dict[str, Any]:
    """Our own errors as written; anything else (a database error with its SQL, parameters
    and connection details) is logged here and reaches the client as "internal error"."""
    formatted: dict[str, Any] = format_error(error, debug)
    original = error.original_error
    if original is None or isinstance(original, GraphQLError):
        return formatted
    log.error("internal error at %s: %r", error.path, original)
    return {k: v for k, v in formatted.items() if k != "extensions"} | {"message": "internal error"}


@dataclass
class LoadedModel:
    estimator: Any
    meta: dict[str, Any]
    elo_estimator: Any = None  # the team-strength model, if training saved one
    elo_meta: dict[str, Any] | None = None  # its metadata and every team's rating


def load_model(path: Path) -> LoadedModel | None:
    """The model `rift-analytics train` saved, with its metadata, and the team-strength model
    beside it (`<name>_elo.joblib` and `.json`) when there is one; None if there is no model."""
    meta_path = path.with_suffix(".json")
    if not path.exists() or not meta_path.exists():
        return None
    loaded = LoadedModel(joblib.load(path), json.loads(meta_path.read_text(encoding="utf-8")))
    elo_path = path.with_name(f"{path.stem}_elo.joblib")
    if elo_path.exists() and elo_path.with_suffix(".json").exists():
        loaded.elo_estimator = joblib.load(elo_path)
        loaded.elo_meta = json.loads(elo_path.with_suffix(".json").read_text(encoding="utf-8"))
    return loaded


SCHEMA = make_executable_schema(
    (files("rift_analytics") / "schema.graphql").read_text(encoding="utf-8"),
    query,
    team_type,
    player_type,
    game_type,
    team_game_type,
    player_game_type,
    datetime_scalar,
    SIDES,
)


def create_app(database_url: str | None = None, model_path: Path | None = None) -> FastAPI:
    url = database_url or db.database_url()
    path = model_path or Path(os.environ.get("RIFT_MODEL_PATH", DEFAULT_MODEL))
    state: dict[str, Any] = {}

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        state["engine"] = create_async_engine(
            url,
            pool_pre_ping=True,
            pool_size=10,
            max_overflow=10,
            pool_timeout=5,  # wait at most 5 s for a free connection
            # Fail fast: a dead host doesn't hang /health, a runaway query stops at 10 s.
            connect_args={"connect_timeout": 5, "options": "-c statement_timeout=10000"},
        )
        state["model"] = load_model(path)
        app.state.engine = state["engine"]  # for tests and metrics
        yield
        await state["engine"].dispose()

    app = FastAPI(title="rift-analytics", lifespan=lifespan)

    @app.get("/health")
    async def health() -> JSONResponse:
        try:
            async with state["engine"].connect() as conn:
                await conn.execute(text("select 1"))
            database = "ok"
        except Exception as exc:  # report, don't crash: this is what /health is for
            database = f"error: {type(exc).__name__}"
        body = {
            "status": "ok" if database == "ok" else "degraded",
            "database": database,
            "model": "loaded" if state["model"] is not None else "missing",
        }
        # 503 when the database is down, so a load balancer or a container check notices.
        return JSONResponse(body, status_code=200 if database == "ok" else 503)

    def context(request: Any, _data: Any) -> dict[str, Any]:
        engine = state["engine"]
        return {
            "request": request,
            "engine": engine,
            "model": state["model"],
            "loaders": Loaders(engine),
        }

    # Ariadne logs every error with a traceback; a refused query can have thousands, so its
    # logger is quiet and internal errors are logged once each by _format_error.
    logging.getLogger("rift_analytics.ariadne").setLevel(logging.CRITICAL)
    graphql = GraphQL(
        SCHEMA,
        context_value=context,
        error_formatter=_format_error,
        logger="rift_analytics.ariadne",
    )
    # A route, not a mount: a mount answers /graphql with a redirect to /graphql/.
    app.add_route("/graphql", graphql.handle_request, methods=["GET", "POST"])
    return app
