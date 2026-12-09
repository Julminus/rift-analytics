"""The loading rules, without a database: what prepare() keeps, drops and derives."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from rift_analytics import etl
from rift_analytics.fixture import write_csv
from rift_analytics.oracles_elixir import COLUMNS

from .conftest import FIXTURE


def first_game(df: pd.DataFrame) -> pd.Series:
    return df["gameid"] == df["gameid"].iloc[0]


def test_fixture_loads_whole(sample: pd.DataFrame) -> None:
    p = etl.prepare(sample)
    assert (p.rows_read, len(p.games), len(p.players)) == (288, 48, 240)
    assert p.dropped_games == p.dropped_rows == {}
    assert p.games_without_10_players == 0
    assert p.missing_columns == []
    assert p.games["gameid"].nunique() == 24
    assert set(p.games["opponent_team_id"]) <= set(p.games["team_id"])
    assert (p.games["opponent_team_id"] != p.games["team_id"]).all()


def test_patch_is_read_as_text(sample: pd.DataFrame) -> None:
    # As a number, '14.10' would load as 14.1 and sort before 14.2.
    assert "14.10" in etl.prepare(sample).patches
    assert etl.patch_row("14.10") == {"patch": "14.10", "major": 14, "minor": 10}
    assert etl.patch_row("25.S1.1") == {"patch": "25.S1.1", "major": None, "minor": None}


def test_ids_are_read_as_text(tmp_path: Path) -> None:
    # A column of digits only must not turn into numbers (or lose leading zeros).
    df = pd.read_csv(FIXTURE, dtype=str)
    df["gameid"] = "00" + df.index.map(lambda i: str(i // 12))
    path = tmp_path / "digits.csv"
    df.to_csv(path, index=False)
    assert {"000", "0023"} <= set(etl.prepare(etl.read_csv(path)).games["gameid"])


def test_missing_required_column_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "x.csv"
    pd.read_csv(FIXTURE).drop(columns=["side", "teamid"]).to_csv(path, index=False)
    with pytest.raises(etl.LoadError, match="lacks required column\\(s\\): side, teamid"):
        etl.read_csv(path)


def test_missing_optional_columns_become_null(sample: pd.DataFrame) -> None:
    p = etl.prepare(sample.drop(columns=["goldat15", "patch", "dpm"]))
    assert p.missing_columns == ["dpm", "goldat15", "patch"]
    assert p.games["goldat15"].isna().all()
    assert p.patches == []


@pytest.mark.filterwarnings("ignore::pandas.errors.PerformanceWarning")
def test_extra_columns_are_ignored(tmp_path: Path) -> None:
    path = tmp_path / "x.csv"
    pd.read_csv(FIXTURE).assign(void_grubs=3).to_csv(path, index=False)
    assert "void_grubs" not in etl.read_csv(path)


@pytest.mark.parametrize(
    ("mutate", "reason"),
    [
        (
            lambda df, g: df.drop(df[g & (df["participantid"] == "200")].index),
            "not one Blue and one Red team row",
        ),
        (
            lambda df, g: df.assign(
                side=df["side"].mask(g & (df["participantid"] == "200"), "Blue")
            ),
            "not one Blue and one Red team row",
        ),
        (
            lambda df, g: df.assign(
                teamid=df["teamid"].mask(g, pd.NA),
                teamname=df["teamname"].mask(g & (df["participantid"] == "100"), pd.NA),
            ),
            "team row without teamid or teamname",
        ),
        (lambda df, g: df.assign(date=df["date"].mask(g, "not a date")), "no valid date"),
        (lambda df, g: df.assign(league=df["league"].mask(g, pd.NA)), "no league"),
        (
            lambda df, g: df.assign(teamid=df["teamid"].mask(g, "fx:team:same")),
            "both sides are the same team",
        ),
    ],
)
def test_bad_games_are_dropped_whole(sample: pd.DataFrame, mutate, reason: str) -> None:  # type: ignore[no-untyped-def]
    p = etl.prepare(mutate(sample, first_game(sample)))
    assert p.dropped_games == {reason: 1}
    assert p.games["gameid"].nunique() == 23
    assert sample["gameid"].iloc[0] not in set(p.players["gameid"])


def test_no_loadable_game_is_an_error(sample: pd.DataFrame) -> None:
    with pytest.raises(etl.LoadError, match="no loadable game in 288 rows"):
        etl.prepare(sample.assign(league=pd.NA))


def test_team_without_id_is_keyed_by_name(sample: pd.DataFrame) -> None:
    p = etl.prepare(sample.assign(teamid=sample["teamid"].mask(first_game(sample), pd.NA)))
    names = set(sample.loc[first_game(sample), "teamname"])
    assert {f"name:{n}" for n in names} <= set(p.teams["team_id"])
    assert {f"name:{n}" for n in names} <= set(p.players["team_id"])


def test_player_keys(sample: pd.DataFrame) -> None:
    df = sample.copy()
    df.loc[0, "playerid"] = pd.NA  # falls back to the name
    df.loc[1, ["playerid", "playername"]] = pd.NA  # no player at all: kept, without a key
    p = etl.prepare(df)
    assert p.players.loc[0, "player_id"] == f"name:{df.loc[0, 'playername']}"
    assert pd.isna(p.players.loc[1, "player_id"])
    assert len(p.players) == 240
    assert p.player_dim["player_id"].notna().all()


def test_names_come_from_the_latest_game(sample: pd.DataFrame) -> None:
    team = sample.loc[0, "teamid"]
    rows = sample["teamid"] == team
    latest = sample.loc[rows, "date"].max()
    df = sample.assign(teamname=sample["teamname"].mask(rows & (sample["date"] == latest), "Renamed"))  # fmt: skip
    p = etl.prepare(df)
    row = p.teams.set_index("team_id").loc[team]
    assert row["team_name"] == "Renamed"
    assert row["last_seen"] == pd.Timestamp(latest)


def test_bad_player_rows_are_dropped_and_counted(sample: pd.DataFrame) -> None:
    df = sample.copy()
    df.loc[0, "position"] = "coach"
    df.loc[1, "champion"] = pd.NA
    df.loc[2, "participantid"] = "11"
    df.loc[3, "side"] = "Purple"
    dup = df.iloc[[6]].assign(kills=99)  # the same participant twice: the last row wins
    p = etl.prepare(pd.concat([df, dup], ignore_index=True))
    assert p.dropped_rows == {
        "position not top/jng/mid/bot/sup": 1,
        "no champion": 1,
        "participantid not a whole number 1-10": 1,
        "side not Blue or Red": 1,
        "duplicate gameid + participantid (kept the last)": 1,
    }
    kept = p.players[(p.players["gameid"] == df.loc[6, "gameid"]) & (p.players["participantid"] == int(df.loc[6, "participantid"]))]  # fmt: skip
    assert kept["kills"].tolist() == [99]


def test_text_is_trimmed_and_position_lowercased(sample: pd.DataFrame) -> None:
    df = sample.assign(
        position=" " + sample["position"].str.upper(), league=sample["league"] + "  "
    )
    p = etl.prepare(df)
    assert len(p.players) == 240
    assert all(not x.endswith(" ") for x in p.leagues)


def test_bans_feed_the_champion_list(sample: pd.DataFrame) -> None:
    p = etl.prepare(sample)
    bans = set(sample[[f"ban{i}" for i in range(1, 6)]].stack().dropna())
    assert bans <= set(p.champions)
    assert "K'Sante" in p.champions or "Kai'Sa" in p.champions  # quotes survive


def test_every_column_in_the_layout_is_known() -> None:
    used = {src for _, src, _ in (*etl.FACT_GAME_METRICS, *etl.FACT_PLAYER_METRICS)}
    used |= {*etl.TEXT_COLUMNS, *etl.OPTIONAL_NUMBER}
    assert used <= set(COLUMNS)


def test_a_bigger_synthetic_file_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "big.csv"
    write_csv(path, 300, seed=9)
    p = etl.prepare(etl.read_csv(path))
    assert (len(p.games), len(p.players)) == (600, 3000)


def test_a_team_row_without_gameid_drops_that_row_not_the_file(sample: pd.DataFrame) -> None:
    df = sample.copy()
    df.loc[5, "gameid"] = pd.NA  # game 1's blue team row
    p = etl.prepare(df)
    assert p.dropped_rows == {"no gameid": 1}
    assert p.dropped_games == {"not one Blue and one Red team row": 1}
    assert p.dropped_game_ids == [sample.loc[0, "gameid"]]
    assert p.games["gameid"].notna().all()


def test_player_rows_without_a_loadable_game_are_counted(sample: pd.DataFrame) -> None:
    g = first_game(sample)
    p = etl.prepare(sample[~(g & sample["position"].eq("team"))])
    assert p.dropped_rows == {"player row of a game with no team rows": 10}
    assert p.dropped_games == {}


def test_a_player_row_without_position_is_counted(sample: pd.DataFrame) -> None:
    df = sample.copy()
    df.loc[0, "position"] = pd.NA
    p = etl.prepare(df)
    assert p.dropped_rows == {"position not top/jng/mid/bot/sup": 1}
    assert p.games_without_10_players == 1


def test_a_game_repeated_in_full_loads_once(sample: pd.DataFrame) -> None:
    g = first_game(sample)
    p = etl.prepare(pd.concat([sample, sample[g]], ignore_index=True))
    assert p.dropped_rows == {"duplicate gameid + participantid (kept the last)": 12}
    assert p.dropped_games == {}
    assert (len(p.games), len(p.players)) == (48, 240)


def test_placeholder_names_are_no_names(sample: pd.DataFrame) -> None:
    df = sample.copy()
    df.loc[[0, 12], "playerid"] = pd.NA  # two different players, both "unknown player"
    df.loc[[0, 12], "playername"] = "unknown player"
    p = etl.prepare(df)
    assert p.players.loc[[0, 12], "player_id"].isna().all()
    assert not p.player_dim["player_id"].str.contains("unknown").any()


def test_non_whole_numbers(sample: pd.DataFrame) -> None:
    df = sample.copy()
    df.loc[0, "participantid"] = "1.5"
    df["gamelength"] = df["gamelength"].astype(float) + 0.5
    p = etl.prepare(df)
    assert p.dropped_rows == {"participantid not a whole number 1-10": 1}
    frame = etl._game_frame(p.games, {k: {} for k in ("team", "league", "patch", "champion")})
    assert frame["game_length_s"].dtype == "Int64"


def test_a_name_missing_on_the_latest_game_keeps_the_earlier_one(sample: pd.DataFrame) -> None:
    team = sample.loc[0, "teamid"]
    rows = sample["teamid"] == team
    latest = sample.loc[rows, "date"].max()
    df = sample.assign(teamname=sample["teamname"].mask(rows & (sample["date"] == latest), pd.NA))
    p = etl.prepare(df)
    row = p.teams.set_index("team_id").loc[team]
    assert row["team_name"] == sample.loc[0, "teamname"]
    assert row["last_seen"] == pd.Timestamp(latest)


def test_names_like_na_are_names(tmp_path: Path) -> None:
    df = pd.read_csv(FIXTURE, dtype=str, keep_default_na=False)
    df.loc[0, "playername"] = "NA"
    df.loc[0, "playerid"] = ""
    path = tmp_path / "na.csv"
    df.to_csv(path, index=False)
    p = etl.prepare(etl.read_csv(path))
    assert p.players.loc[0, "player_id"] == "name:NA"


def test_rows_without_participantid_are_not_duplicates(sample: pd.DataFrame) -> None:
    # Team rows without their 100/200 must not collapse into one "duplicate".
    df = sample.assign(
        participantid=sample["participantid"].mask(sample["position"] == "team", pd.NA)
    )
    p = etl.prepare(df)
    assert (p.dropped_games, p.dropped_rows) == ({}, {})
    assert len(p.games) == 48


def test_unknown_team_keeps_its_game(sample: pd.DataFrame) -> None:
    g = first_game(sample) & (sample["side"] == "Blue")
    p = etl.prepare(
        sample.assign(
            teamid=sample["teamid"].mask(g, pd.NA),
            teamname=sample["teamname"].mask(g, "unknown team"),
        )
    )
    assert p.dropped_games == {}
    assert "name:unknown team" in set(p.teams["team_id"])


def test_no_loadable_game_names_rows_and_games(sample: pd.DataFrame) -> None:
    df = sample.assign(league=pd.NA)
    df.loc[0, "gameid"] = pd.NA
    with pytest.raises(etl.LoadError, match=r"'no league': 24, 'no gameid': 1"):
        etl.prepare(df)
