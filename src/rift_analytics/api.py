"""The GraphQL API: FastAPI + Ariadne (schema first, `schema.graphql`), on the star schema.

- Every request gets its own DataLoaders, so a query for 20 games with their teams,
  players and champions makes a fixed number of SQL statements, not one per game or per
  player (the N+1 problem). `tests/test_api.py` counts them.
- Lists use cursors (`first`/`after`). A cursor is an opaque, base64-encoded offset: simple
  and stable while the data doesn't change between pages. A load between two page requests
  can shift rows; keyset cursors would avoid that, at the cost of one cursor format per sort.
- `predictWinProbability` uses the model `rift-analytics train` saved (RIFT_MODEL_PATH,
  default models/win15.joblib); without it, that field returns an error and the rest works.
- `GET /health` reports whether the database answers and whether the model is loaded.
"""

from __future__ import annotations

import base64
import json
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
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
    make_executable_schema,
)
from ariadne.asgi import GraphQL
from fastapi import FastAPI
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
DEFAULT_MODEL = Path("models/win15.joblib")
SIDES = EnumType("Side", {"BLUE": "Blue", "RED": "Red"})


# ---------------------------------------------------------------- pagination


def _cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(f"offset:{offset}".encode()).decode()


def _offset(after: str | None) -> int:
    if after is None:
        return 0
    try:
        kind, _, n = base64.urlsafe_b64decode(after.encode()).decode().partition(":")
        if kind != "offset" or not n.isdigit():
            raise ValueError
    except ValueError as exc:  # binascii.Error and UnicodeDecodeError are ValueErrors
        raise GraphQLError(f"invalid cursor {after!r}") from exc
    return int(n) + 1


def _first(first: int) -> int:
    if not 1 <= first <= MAX_PAGE:
        raise GraphQLError(f"first must be between 1 and {MAX_PAGE}, not {first}")
    return first


async def _page(
    engine: AsyncEngine, stmt: Select[Any], first: int, after: str | None
) -> tuple[list[Row[Any]], dict[str, Any]]:
    """One page of an ordered select, and its pageInfo (one row more tells if there's a next)."""
    start = _offset(after)
    n = _first(first)
    async with engine.connect() as conn:
        rows = list((await conn.execute(stmt.offset(start).limit(n + 1))).all())
    has_next = len(rows) > n
    rows = rows[:n]
    end = _cursor(start + len(rows) - 1) if rows else None
    return rows, {"hasNextPage": has_next, "endCursor": end}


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
    team: DataLoader[Any, Any] = field(init=False)
    player: DataLoader[Any, Any] = field(init=False)
    champion: DataLoader[Any, Any] = field(init=False)
    league: DataLoader[Any, Any] = field(init=False)
    patch: DataLoader[Any, Any] = field(init=False)
    record: DataLoader[Any, Any] = field(init=False)
    sides: DataLoader[Any, Any] = field(init=False)
    players_of_side: DataLoader[Any, Any] = field(init=False)

    def __post_init__(self) -> None:
        self.team = _loader(self._by_key(dim_team, "team_key"))
        self.player = _loader(self._by_key(dim_player, "player_key"))
        self.champion = _loader(self._by_key(dim_champion, "champion_key"))
        self.league = _loader(self._by_key(dim_league, "league_key"))
        self.patch = _loader(self._by_key(dim_patch, "patch_key"))
        self.record = _loader(self._records, default={"games": 0, "wins": 0})
        self.sides = _loader(self._sides, default=[])
        self.players_of_side = _loader(self._players_of_side, default=[])

    async def _all(self, stmt: Any) -> list[Any]:
        async with self.engine.connect() as conn:
            return list((await conn.execute(stmt)).all())

    def _by_key(self, table: Any, key: str) -> Callable[[list[Any]], Awaitable[dict[Any, Any]]]:
        async def fetch(keys: list[Any]) -> dict[Any, Any]:
            rows = await self._all(select(table).where(table.c[key].in_(keys)))
            return {r._mapping[key]: r._mapping for r in rows}

        return fetch

    async def _records(self, keys: list[int]) -> dict[int, dict[str, int]]:
        stmt = (
            select(fact_game.c.team_key, func.count(), func.count().filter(fact_game.c.result))
            .where(fact_game.c.team_key.in_(keys))
            .group_by(fact_game.c.team_key)
        )
        return {r[0]: {"games": r[1], "wins": r[2]} for r in await self._all(stmt)}

    async def _sides(self, gameids: list[str]) -> dict[str, list[Any]]:
        rows = await self._all(select(fact_game).where(fact_game.c.gameid.in_(gameids)))
        out: dict[str, list[Any]] = {}
        for r in sorted(rows, key=lambda r: r.side):  # Blue before Red
            out.setdefault(r.gameid, []).append(r._mapping)
        return out

    async def _players_of_side(
        self, keys: list[tuple[str, str]]
    ) -> dict[tuple[str, str], list[Any]]:
        stmt = (
            select(fact_player_game)
            .where(tuple_(fact_player_game.c.gameid, fact_player_game.c.side).in_(keys))
            .order_by(fact_player_game.c.participantid)
        )
        out: dict[tuple[str, str], list[Any]] = {}
        for r in await self._all(stmt):
            out.setdefault((r.gameid, r.side), []).append(r._mapping)
        return out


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
    engine, loaders = _ctx(info)
    stmt = select(dim_team).order_by(dim_team.c.team_name, dim_team.c.team_key)
    if league is not None:
        played = (
            select(fact_game.c.team_key)
            .join(dim_league, dim_league.c.league_key == fact_game.c.league_key)
            .where(dim_league.c.league_name == league)
        )
        stmt = stmt.where(dim_team.c.team_key.in_(played))
    rows, page = await _page(engine, stmt, first, after)
    for r in rows:
        loaders.team.prime(r.team_key, r._mapping)
    return {"nodes": [_team(r._mapping) for r in rows], "pageInfo": page}


@query.field("team")
async def resolve_team(_: Any, info: Any, id: str) -> dict[str, Any] | None:
    engine, _loaders = _ctx(info)
    async with engine.connect() as conn:
        row = (await conn.execute(select(dim_team).where(dim_team.c.team_id == id))).first()
    return _team(row._mapping) if row else None


@query.field("players")
async def resolve_players(
    _: Any, info: Any, first: int, after: str | None = None, search: str | None = None
) -> dict[str, Any]:
    engine, _loaders = _ctx(info)
    stmt = select(dim_player).order_by(dim_player.c.player_name, dim_player.c.player_key)
    if search:
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(dim_player.c.player_name.ilike(f"%{escaped}%", escape="\\"))
    rows, page = await _page(engine, stmt, first, after)
    return {"nodes": [_player(r._mapping) for r in rows], "pageInfo": page}


@query.field("player")
async def resolve_player(_: Any, info: Any, id: str) -> dict[str, Any] | None:
    engine, _loaders = _ctx(info)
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
    engine, loaders = _ctx(info)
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
    rows, page = await _page(engine, stmt, first, after)
    sides = await loaders.sides.load_many([r.gameid for r in rows])
    return {"nodes": [g for s in sides if (g := _game(s))], "pageInfo": page}


@query.field("game")
async def resolve_game(_: Any, info: Any, id: str) -> dict[str, Any] | None:
    _engine, loaders = _ctx(info)
    return _game(await loaders.sides.load(id))


@query.field("patches")
async def resolve_patches(_: Any, info: Any) -> list[dict[str, Any]]:
    engine, _loaders = _ctx(info)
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
    engine, _loaders = _ctx(info)
    start, n = _offset(after), _first(first)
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
        for r in rows[:n]
    ]
    end = _cursor(start + len(nodes) - 1) if nodes else None
    return {"nodes": nodes, "pageInfo": {"hasNextPage": len(rows) > n, "endCursor": end}}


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
    p = model.win_probability(loaded.estimator, input["side"], diffs)
    return {
        "side": input["side"],
        "probability": round(p, 4),
        "model": loaded.meta["model"],
        "trainedOnPatches": loaded.meta["trained_on_patches"],
    }


@team_type.field("record")
async def resolve_record(team: dict[str, Any], info: Any) -> dict[str, Any]:
    r = await _ctx(info)[1].record.load(team["key"])
    return {**r, "winRate": round(r["wins"] / r["games"], 4) if r["games"] else None}


@team_type.field("games")
async def resolve_team_games(
    team: dict[str, Any], info: Any, first: int, after: str | None = None
) -> dict[str, Any]:
    engine, _loaders = _ctx(info)
    stmt = (
        select(fact_game)
        .where(fact_game.c.team_key == team["key"])
        .order_by(fact_game.c.game_date.desc(), fact_game.c.gameid)
    )
    rows, page = await _page(engine, stmt, first, after)
    return {"nodes": [_team_game(r._mapping) for r in rows], "pageInfo": page}


@player_type.field("games")
async def resolve_player_games(
    player: dict[str, Any], info: Any, first: int, after: str | None = None
) -> dict[str, Any]:
    engine, _loaders = _ctx(info)
    stmt = (
        select(fact_player_game, fact_game.c.game_date)
        .join(
            fact_game,
            (fact_game.c.gameid == fact_player_game.c.gameid)
            & (fact_game.c.side == fact_player_game.c.side),
        )
        .where(fact_player_game.c.player_key == player["key"])
        .order_by(fact_game.c.game_date.desc(), fact_player_game.c.gameid)
    )
    rows, page = await _page(engine, stmt, first, after)
    return {"nodes": [_player_game(r._mapping) for r in rows], "pageInfo": page}


@game_type.field("league")
async def resolve_game_league(game: dict[str, Any], info: Any) -> str:
    return str((await _ctx(info)[1].league.load(game["row"]["league_key"]))["league_name"])


@game_type.field("patch")
async def resolve_game_patch(game: dict[str, Any], info: Any) -> str | None:
    key = game["row"]["patch_key"]
    return None if key is None else str((await _ctx(info)[1].patch.load(key))["patch"])


@game_type.field("winner")
async def resolve_winner(game: dict[str, Any], info: Any) -> dict[str, Any]:
    side = game["blue"] if game["blue"]["won"] else game["red"]
    return _team(await _ctx(info)[1].team.load(side["row"]["team_key"]))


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


@dataclass
class LoadedModel:
    estimator: Any
    meta: dict[str, Any]


def load_model(path: Path) -> LoadedModel | None:
    """The model `rift-analytics train` saved, with its metadata; None if there is none."""
    meta_path = path.with_suffix(".json")
    if not path.exists() or not meta_path.exists():
        return None
    return LoadedModel(joblib.load(path), json.loads(meta_path.read_text(encoding="utf-8")))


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
        state["engine"] = create_async_engine(url, pool_pre_ping=True)
        state["model"] = load_model(path)
        app.state.engine = state["engine"]  # for tests and metrics
        yield
        await state["engine"].dispose()

    app = FastAPI(title="rift-analytics", lifespan=lifespan)

    @app.get("/health")
    async def health() -> dict[str, str]:
        try:
            async with state["engine"].connect() as conn:
                await conn.execute(text("select 1"))
            database = "ok"
        except Exception as exc:  # report, don't crash: this is what /health is for
            database = f"error: {type(exc).__name__}"
        return {
            "status": "ok" if database == "ok" else "degraded",
            "database": database,
            "model": "loaded" if state["model"] is not None else "missing",
        }

    def context(request: Any, _data: Any) -> dict[str, Any]:
        engine = state["engine"]
        return {
            "request": request,
            "engine": engine,
            "model": state["model"],
            "loaders": Loaders(engine),
        }

    graphql = GraphQL(SCHEMA, context_value=context)
    # A route, not a mount: a mount answers /graphql with a redirect to /graphql/.
    app.add_route("/graphql", graphql.handle_request, methods=["GET", "POST"])
    return app
