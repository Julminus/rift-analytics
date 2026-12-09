"""Loading into a real Postgres: idempotency, replacement, and what the keys point at."""

from __future__ import annotations

import pandas as pd
import pytest
from sqlalchemy import Engine, text

from rift_analytics import etl

from .conftest import count

pytestmark = pytest.mark.postgres


def rows(engine: Engine, sql: str) -> list[tuple[object, ...]]:
    with engine.connect() as conn:
        return [tuple(r) for r in conn.execute(text(sql))]


def snapshot(engine: Engine) -> dict[str, list[tuple[object, ...]]]:
    return {
        t: rows(engine, f"select * from {t} order by 1, 2")
        for t in (
            "dim_league",
            "dim_patch",
            "dim_team",
            "dim_player",
            "dim_champion",
            "fact_game",
            "fact_player_game",
        )
    }


def test_load_fills_every_table(pg: Engine, sample: pd.DataFrame) -> None:
    result = etl.load(pg, etl.prepare(sample))
    assert (result.games, result.team_rows, result.player_rows) == (24, 48, 240)
    assert count(pg, "fact_game") == 48
    assert count(pg, "fact_player_game") == 240
    assert count(pg, "dim_league") == 3
    assert count(pg, "dim_patch") == 10
    assert count(pg, "dim_team") == sample.loc[sample["position"] == "team", "teamid"].nunique()
    players = sample[sample["position"] != "team"]
    # Partial games miss some player ids: those players are keyed by name.
    assert (
        count(pg, "dim_player")
        == players["playerid"].fillna("name:" + players["playername"]).nunique()
    )
    assert count(pg, "dim_champion") > 0


def test_loading_twice_changes_nothing(pg: Engine, sample: pd.DataFrame) -> None:
    etl.load(pg, etl.prepare(sample))
    before = snapshot(pg)
    etl.load(pg, etl.prepare(sample))
    assert snapshot(pg) == before


def test_a_corrected_file_replaces_its_games_only(pg: Engine, sample: pd.DataFrame) -> None:
    etl.load(pg, etl.prepare(sample))
    first, second = sample["gameid"].unique()[:2]
    other_before = rows(pg, f"select * from fact_player_game where gameid = '{second}' order by 2")

    fixed = sample[sample["gameid"] == first].copy()
    fixed.loc[fixed["participantid"] == "100", "kills"] = 42
    fixed = fixed[fixed["participantid"] != "5"]  # a player row the corrected file no longer has
    etl.load(pg, etl.prepare(fixed))

    assert rows(pg, f"select kills from fact_game where gameid = '{first}' and side = 'Blue'") == [(42,)]  # fmt: skip
    assert count(pg, "fact_player_game") == 239
    assert rows(pg, f"select * from fact_player_game where gameid = '{second}' order by 2") == other_before  # fmt: skip


def test_an_older_file_does_not_rename_a_team(pg: Engine, sample: pd.DataFrame) -> None:
    team = sample.loc[sample["position"] == "team", "teamid"].iloc[0]
    is_team = sample["teamid"] == team
    latest = sample.loc[is_team, "date"].max()
    newer = sample.assign(teamname=sample["teamname"].mask(is_team, "New Name"))
    etl.load(pg, etl.prepare(newer))
    older = sample[(sample["date"] < latest) | ~is_team].assign(
        teamname=sample["teamname"].mask(is_team, "Old Name")
    )
    etl.load(pg, etl.prepare(older))
    assert rows(pg, f"select team_name from dim_team where team_id = '{team}'") == [("New Name",)]


def test_keys_point_at_the_right_rows(pg: Engine, sample: pd.DataFrame) -> None:
    etl.load(pg, etl.prepare(sample))
    src = sample.iloc[0]
    got = rows(
        pg,
        f"""
        select l.league_name, p.patch, t.team_name, o.team_name, pl.player_name, c.champion_name,
               b.champion_name, f.result, fp.kills, f.game_date
        from fact_player_game fp
        join fact_game f using (gameid, side)
        join dim_league l on l.league_key = f.league_key
        join dim_patch p on p.patch_key = f.patch_key
        join dim_team t on t.team_key = fp.team_key
        join dim_team o on o.team_key = f.opponent_team_key
        join dim_player pl on pl.player_key = fp.player_key
        join dim_champion c on c.champion_key = fp.champion_key
        join dim_champion b on b.champion_key = f.ban1_champion_key
        where fp.gameid = '{src["gameid"]}' and fp.participantid = 1
        """,
    )
    team_rows = sample[(sample["gameid"] == src["gameid"]) & (sample["position"] == "team")]
    blue, red = team_rows.iloc[0], team_rows.iloc[1]
    assert got == [
        (
            src["league"], src["patch"], src["teamname"], red["teamname"], src["playername"],
            src["champion"], blue["ban1"], bool(int(blue["result"])), int(src["kills"]),
            pd.Timestamp(src["date"]).to_pydatetime(),
        )
    ]  # fmt: skip


def test_partial_games_load_with_null_timeline(pg: Engine, sample: pd.DataFrame) -> None:
    etl.load(pg, etl.prepare(sample))
    partial = sample.loc[sample["datacompleteness"] == "partial", "gameid"].nunique()
    assert partial > 0
    assert rows(
        pg,
        "select count(*) from fact_game where data_completeness = 'partial' and goldat15 is null",
    ) == [(partial * 2,)]


def test_a_failed_load_leaves_nothing_behind(pg: Engine, sample: pd.DataFrame) -> None:
    prepared = etl.prepare(sample)
    prepared.players.loc[prepared.players.index[-1], "position"] = "coach"  # breaks a CHECK
    with pytest.raises(Exception, match="ck_fact_player_game_position"):
        etl.load(pg, prepared)
    assert count(pg, "fact_game") == count(pg, "dim_team") == 0


def test_a_game_that_turns_invalid_is_removed(pg: Engine, sample: pd.DataFrame) -> None:
    etl.load(pg, etl.prepare(sample))
    first = sample["gameid"].iloc[0]
    broken = sample.assign(league=sample["league"].mask(sample["gameid"] == first, pd.NA))
    result = etl.load(pg, etl.prepare(broken))
    assert result.dropped_games == {"no league": 1}
    assert rows(pg, f"select count(*) from fact_game where gameid = '{first}'") == [(0,)]
    assert count(pg, "fact_game") == 46


def test_a_team_row_without_gameid_still_loads_the_rest(pg: Engine, sample: pd.DataFrame) -> None:
    df = sample.copy()
    df.loc[5, "gameid"] = pd.NA
    result = etl.load(pg, etl.prepare(df))
    assert (result.games, result.player_rows) == (23, 230)


def test_a_file_without_the_name_keeps_the_stored_one(pg: Engine, sample: pd.DataFrame) -> None:
    etl.load(pg, etl.prepare(sample))
    team = sample.loc[0, "teamid"]
    name = sample.loc[0, "teamname"]
    later = sample.assign(
        teamname=sample["teamname"].mask(sample["teamid"] == team, pd.NA),
        date="2030-01-01 00:00:00",
    )
    etl.load(pg, etl.prepare(later))
    assert rows(pg, f"select team_name, last_seen from dim_team where team_id = '{team}'") == [
        (name, pd.Timestamp("2030-01-01").to_pydatetime())
    ]


def test_a_game_that_lost_its_team_rows_is_removed(pg: Engine, sample: pd.DataFrame) -> None:
    etl.load(pg, etl.prepare(sample))
    first = sample["gameid"].iloc[0]
    result = etl.load(
        pg, etl.prepare(sample[~((sample["gameid"] == first) & (sample["position"] == "team"))])
    )
    assert result.dropped_rows == {"player row of a game with no team rows": 10}
    assert rows(pg, f"select count(*) from fact_player_game where gameid = '{first}'") == [(0,)]
