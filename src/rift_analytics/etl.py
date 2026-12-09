"""Load an Oracle's Elixir CSV into the star schema.

Two steps, so the rules can be tested without a database:

- prepare(): read the CSV, check it, and split it into dimension values and fact rows.
  Games that can't be loaded (not exactly one blue and one red team row, no team, no
  date) are dropped and counted, never half-loaded.
- load(): in one transaction, upsert the dimensions, delete the facts of every game in
  the file and insert them again. Loading the same file twice leaves the same rows;
  loading a corrected file replaces those games; other games are untouched.
"""

from __future__ import annotations

import re
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import pandas as pd
import psycopg
from psycopg import sql
from sqlalchemy import Boolean, Connection, Engine, Integer, Table, select
from sqlalchemy.dialects.postgresql import insert

from rift_analytics.fixture import POSITIONS
from rift_analytics.schema import (
    FACT_GAME_METRICS,
    FACT_PLAYER_METRICS,
    Metric,
    dim_champion,
    dim_league,
    dim_patch,
    dim_player,
    dim_team,
    fact_game,
    fact_player_game,
)

# Without these the file can't be loaded at all; every metric column is optional.
REQUIRED = (
    "gameid", "datacompleteness", "league", "date", "participantid", "side", "position",
    "playername", "playerid", "teamname", "teamid", "champion",
)  # fmt: skip
OPTIONAL_TEXT = ("url", "split", "patch", "ban1", "ban2", "ban3", "ban4", "ban5")
OPTIONAL_NUMBER = ("year", "playoffs", "game", "gamelength")
TEXT_COLUMNS = (*REQUIRED, *OPTIONAL_TEXT)
DELETE_CHUNK = 5_000
OTHER_SIDE = {"Blue": "Red", "Red": "Blue"}


class LoadError(ValueError):
    """The file can't be loaded (a required column is missing, or no game is valid)."""


@dataclass
class Prepared:
    """One file, split into what each table needs."""

    games: pd.DataFrame  # team rows, one per side of each valid game
    players: pd.DataFrame  # player rows of the valid games
    leagues: list[str]
    patches: list[str]
    champions: list[str]
    teams: pd.DataFrame  # team_id, team_name, last_seen
    player_dim: pd.DataFrame  # player_id, player_name, last_seen
    rows_read: int
    dropped_games: dict[str, int] = field(default_factory=dict)  # reason -> games
    dropped_player_rows: dict[str, int] = field(default_factory=dict)  # reason -> rows
    missing_columns: list[str] = field(default_factory=list)


@dataclass
class LoadResult:
    games: int
    team_rows: int
    player_rows: int
    rows_read: int
    dropped_games: dict[str, int]
    dropped_player_rows: dict[str, int]
    missing_columns: list[str]
    seconds: float


def read_csv(path: Path) -> pd.DataFrame:
    """Read the columns the schema uses. Ids, names and the patch are read as text:
    as a number, patch '14.10' would become 14.1."""
    wanted = {*TEXT_COLUMNS, *OPTIONAL_NUMBER}
    wanted |= {src for _, src, _ in (*FACT_GAME_METRICS, *FACT_PLAYER_METRICS)}
    header = pd.read_csv(path, nrows=0).columns
    missing = [c for c in REQUIRED if c not in header]
    if missing:
        raise LoadError(f"{path.name} lacks required column(s): {', '.join(missing)}")
    return pd.read_csv(
        path,
        usecols=[c for c in header if c in wanted],
        dtype={c: "string" for c in TEXT_COLUMNS if c in header},
        low_memory=False,
    )


def prepare(df: pd.DataFrame) -> Prepared:
    rows_read = len(df)
    metric_sources = {src for _, src, _ in (*FACT_GAME_METRICS, *FACT_PLAYER_METRICS)}
    missing = sorted(c for c in (*OPTIONAL_TEXT, *OPTIONAL_NUMBER, *metric_sources) if c not in df)
    df = df.copy()
    for c in missing:
        df[c] = pd.NA
    for c in TEXT_COLUMNS:
        df[c] = df[c].astype("string").str.strip().replace("", pd.NA)
    df["position"] = df["position"].str.lower()
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d %H:%M:%S", errors="coerce")
    df["participantid"] = pd.to_numeric(df["participantid"], errors="coerce")

    dropped: dict[str, int] = {}
    teams = df[df["position"].eq("team").fillna(False)].copy()
    teams["team_id"] = teams["teamid"].fillna("name:" + teams["teamname"])
    bad = _invalid_games(teams)
    for reason, ids in bad.items():
        dropped[reason] = len(ids)
    all_bad = set().union(*bad.values()) if bad else set()
    games = teams[~teams["gameid"].isin(all_bad)].copy()
    if games.empty:
        raise LoadError(f"no loadable game in {rows_read} rows (dropped: {dropped or 'none'})")
    team_of = games.set_index(["gameid", "side"])["team_id"]

    def team_on(gameids: pd.Series, sides: pd.Series) -> Any:
        return team_of.reindex(list(zip(gameids, sides, strict=True))).to_numpy()

    games["opponent_team_id"] = team_on(games["gameid"], games["side"].map(OTHER_SIDE))
    players, dropped_players = _valid_players(df, set(games["gameid"]))
    # A player's team is the team row's team on that side, so it always matches fact_game.
    players["team_id"] = team_on(players["gameid"], players["side"])
    game_date = games.drop_duplicates("gameid").set_index("gameid")["date"]
    players["date"] = players["gameid"].map(game_date)
    games = games.sort_values("date")
    players = players.sort_values("date")
    players["player_id"] = players["playerid"].fillna("name:" + players["playername"])
    named = players.dropna(subset=["player_id"])
    bans = pd.concat([games[f"ban{i}"] for i in range(1, 6)])
    return Prepared(
        games=games,
        players=players,
        leagues=sorted(games["league"].dropna().unique()),
        patches=sorted(games["patch"].dropna().unique()),
        champions=sorted(set(players["champion"]) | set(bans.dropna())),
        teams=_latest(games, "team_id", "teamname", "team_name"),
        player_dim=_latest(named, "player_id", "playername", "player_name"),
        rows_read=rows_read,
        dropped_games=dropped,
        dropped_player_rows=dropped_players,
        missing_columns=missing,
    )


def _invalid_games(teams: pd.DataFrame) -> dict[str, set[str]]:
    """Games that can't be loaded, by reason (a game is listed under its first reason)."""
    reasons: dict[str, set[str]] = {}
    no_game_id = teams["gameid"].isna()
    if no_game_id.any():
        reasons["team row without gameid"] = {"<missing>"}
    t = teams[~no_game_id]
    sides = t.groupby("gameid")["side"].agg(lambda s: tuple(sorted(s.dropna())))
    seen: set[str] = set()

    def add(reason: str, ids: Iterable[str]) -> None:
        new = set(ids) - seen
        if new:
            reasons[reason] = new
            seen.update(new)

    add("not one Blue and one Red team row", sides.index[sides != ("Blue", "Red")])
    add("team row without teamid or teamname", t.loc[t["team_id"].isna(), "gameid"])
    add("no league", t.loc[t["league"].isna(), "gameid"])
    add("no valid date", t.loc[t["date"].isna(), "gameid"])
    same = t.groupby("gameid")["team_id"].nunique()
    add("both sides are the same team", same.index[same < 2])
    return reasons


def _valid_players(df: pd.DataFrame, game_ids: set[str]) -> tuple[pd.DataFrame, dict[str, int]]:
    in_games = df[df["gameid"].isin(game_ids) & (df["position"] != "team")]
    rows = in_games[in_games["position"].isin(POSITIONS)]
    dropped: dict[str, int] = {}
    if len(rows) < len(in_games):
        dropped["position not top/jng/mid/bot/sup"] = len(in_games) - len(rows)
    checks = [
        ("participantid not 1-10", ~rows["participantid"].between(1, 10)),
        ("side not Blue or Red", ~rows["side"].isin(("Blue", "Red"))),
        ("no champion", rows["champion"].isna()),
    ]
    keep = pd.Series(True, index=rows.index)
    for reason, bad in checks:
        bad = bad.fillna(True) & keep
        if bad.any():
            dropped[reason] = int(bad.sum())
        keep &= ~bad
    rows = rows[keep]
    dupes = rows.duplicated(["gameid", "participantid"], keep="last")
    if dupes.any():
        dropped["duplicate gameid + participantid (kept the last)"] = int(dupes.sum())
    return rows[~dupes].copy(), dropped


def _latest(rows: pd.DataFrame, key: str, name_col: str, out_name: str) -> pd.DataFrame:
    """One row per natural key: the name and date of its latest game (rows are sorted by
    date). A key with no name is named after itself."""
    last = rows.dropna(subset=[key]).groupby(key).tail(1)
    return pd.DataFrame(
        {
            key: last[key],
            out_name: last[name_col].fillna(last[key]),
            "last_seen": last["date"],
        }
    ).reset_index(drop=True)


def patch_row(patch: str) -> dict[str, Any]:
    """A dim_patch row: '14.10' -> major 14, minor 10; other shapes keep null parts."""
    m = re.fullmatch(r"(\d+)\.(\d+)", patch)
    return {"patch": patch, "major": int(m[1]) if m else None, "minor": int(m[2]) if m else None}


# ------------------------------------------------------------------------- load


def load(engine: Engine, prepared: Prepared) -> LoadResult:
    started = time.perf_counter()
    p = prepared
    with engine.begin() as conn:
        _insert_new(conn, dim_league, "league_name", [{"league_name": x} for x in p.leagues])
        _insert_new(conn, dim_patch, "patch", [patch_row(x) for x in p.patches])
        _insert_new(
            conn, dim_champion, "champion_name", [{"champion_name": x} for x in p.champions]
        )
        _upsert_latest(conn, dim_team, "team_id", "team_name", p.teams)
        _upsert_latest(conn, dim_player, "player_id", "player_name", p.player_dim)

        keys = {
            "league": _keys(conn, dim_league, "league_name", "league_key"),
            "patch": _keys(conn, dim_patch, "patch", "patch_key"),
            "champion": _keys(conn, dim_champion, "champion_name", "champion_key"),
            "team": _keys(conn, dim_team, "team_id", "team_key"),
            "player": _keys(conn, dim_player, "player_id", "player_key"),
        }
        game_ids = list(p.games["gameid"].unique())
        for i in range(0, len(game_ids), DELETE_CHUNK):  # cascades to fact_player_game
            chunk = game_ids[i : i + DELETE_CHUNK]
            conn.execute(fact_game.delete().where(fact_game.c.gameid.in_(chunk)))
        _copy(conn, fact_game, _game_frame(p.games, keys))
        _copy(conn, fact_player_game, _player_frame(p.players, keys))
    return LoadResult(
        games=len(game_ids),
        team_rows=len(p.games),
        player_rows=len(p.players),
        rows_read=p.rows_read,
        dropped_games=p.dropped_games,
        dropped_player_rows=p.dropped_player_rows,
        missing_columns=p.missing_columns,
        seconds=round(time.perf_counter() - started, 2),
    )


def _insert_new(conn: Connection, table: Table, key: str, rows: list[dict[str, Any]]) -> None:
    """Insert the rows whose natural key isn't there yet (their other columns derive from
    the key, so an existing row never needs an update)."""
    if rows:
        conn.execute(insert(table).on_conflict_do_nothing(index_elements=[key]), rows)


def _upsert_latest(conn: Connection, table: Table, key: str, name: str, df: pd.DataFrame) -> None:
    """Insert new keys; for known keys take the name only from a game at least as recent
    as the one already stored, so loading an older file never renames a team back."""
    if df.empty:
        return
    stmt = insert(table)
    conn.execute(
        stmt.on_conflict_do_update(
            index_elements=[key],
            set_={name: stmt.excluded[name], "last_seen": stmt.excluded["last_seen"]},
            where=stmt.excluded["last_seen"] >= table.c.last_seen,
        ),
        _records(df),
    )


def _keys(conn: Connection, table: Table, natural: str, surrogate: str) -> dict[str, int]:
    return dict(conn.execute(select(table.c[natural], table.c[surrogate])).all())


def _convert(df: pd.DataFrame, metrics: Sequence[Metric]) -> pd.DataFrame:
    out = pd.DataFrame(index=df.index)
    for name, src, type_ in metrics:
        values = pd.to_numeric(df[src], errors="coerce")
        if type_ is Boolean:
            out[name] = values.map({1: True, 0: False}).astype("boolean")
        elif type_ is Integer:
            out[name] = values.round().astype("Int64")
        else:
            out[name] = values.astype("Float64")
    return out


def _plain(df: pd.DataFrame) -> pd.DataFrame:
    """Plain Python values (int, float, bool, str, datetime) with None for missing ones."""
    return df.astype(object).where(df.notna(), None)


def _records(df: pd.DataFrame) -> list[dict[str, Any]]:
    return list(_plain(df).to_dict("records"))


def _copy(conn: Connection, table: Table, df: pd.DataFrame) -> None:
    """COPY the frame into the table, inside the open transaction. One stream instead of
    one INSERT per row: 100,000 player rows took 14.5 s with executemany."""
    if df.empty:
        return
    columns = sql.SQL(", ").join(map(sql.Identifier, df.columns))
    stmt = sql.SQL("COPY {} ({}) FROM STDIN").format(sql.Identifier(table.name), columns)
    raw = cast("psycopg.Connection[Any]", conn.connection.dbapi_connection)
    with raw.cursor() as cur, cur.copy(stmt) as copy:
        for row in _plain(df).itertuples(index=False, name=None):
            copy.write_row(row)


def _game_frame(games: pd.DataFrame, keys: dict[str, dict[str, int]]) -> pd.DataFrame:
    out = _convert(games, FACT_GAME_METRICS)
    out["gameid"] = games["gameid"]
    out["side"] = games["side"]
    out["team_key"] = _key(games["team_id"], keys["team"])
    out["opponent_team_key"] = _key(games["opponent_team_id"], keys["team"])
    out["league_key"] = _key(games["league"], keys["league"])
    out["patch_key"] = _key(games["patch"], keys["patch"])
    out["game_date"] = games["date"]
    out["year"] = pd.to_numeric(games["year"], errors="coerce").astype("Int64")
    out["split"] = games["split"]
    out["playoffs"] = (
        pd.to_numeric(games["playoffs"], errors="coerce").map({1: True, 0: False}).astype("boolean")
    )
    out["game_in_series"] = pd.to_numeric(games["game"], errors="coerce").astype("Int64")
    out["data_completeness"] = games["datacompleteness"].fillna("unknown")
    out["url"] = games["url"]
    out["game_length_s"] = pd.to_numeric(games["gamelength"], errors="coerce").astype("Int64")
    for i in range(1, 6):
        out[f"ban{i}_champion_key"] = _key(games[f"ban{i}"], keys["champion"])
    return out


def _player_frame(players: pd.DataFrame, keys: dict[str, dict[str, int]]) -> pd.DataFrame:
    out = _convert(players, FACT_PLAYER_METRICS)
    out["gameid"] = players["gameid"]
    out["participantid"] = players["participantid"].astype("Int64")
    out["side"] = players["side"]
    out["position"] = players["position"]
    out["player_key"] = _key(players["player_id"], keys["player"])
    out["team_key"] = _key(players["team_id"], keys["team"])
    out["champion_key"] = _key(players["champion"], keys["champion"])
    return out


def _key(values: pd.Series, keys: dict[str, int]) -> pd.Series:
    """Natural keys to surrogate keys, as nullable integers (a plain map gives floats
    once one value is missing, and COPY rejects '12.0' for an integer column)."""
    return values.map(keys).astype("Int64")
