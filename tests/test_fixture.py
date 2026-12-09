from __future__ import annotations

import csv
from pathlib import Path

import pytest

from rift_analytics.fixture import generate, write_csv
from rift_analytics.oracles_elixir import COLUMNS

ROWS = generate(60, seed=5)
GAMES = [ROWS[i : i + 12] for i in range(0, len(ROWS), 12)]
FULL = [g for g in GAMES if g[0]["datacompleteness"] == "complete"]


def test_shape_matches_oracles_elixir() -> None:
    assert len(ROWS) == 60 * 12
    assert all(list(r) == list(COLUMNS) for r in ROWS)
    for game in GAMES:
        assert [r["participantid"] for r in game] == [*"12345", "100", *"6789", "10", "200"]
        assert [r["position"] for r in game[:6]] == ["top", "jng", "mid", "bot", "sup", "team"]
        assert {r["gameid"] for r in game} == {game[0]["gameid"]}


def test_same_seed_same_data_other_seed_other_data() -> None:
    assert generate(60, seed=5) == ROWS
    assert generate(60, seed=6) != ROWS


@pytest.mark.parametrize("col", ["kills", "deaths", "totalgold", "goldat15", "xpat10"])
def test_team_row_is_the_sum_of_its_players(col: str) -> None:
    for game in FULL:
        for side in (game[:6], game[6:]):
            assert int(side[5][col]) == sum(int(r[col]) for r in side[:5])


def test_one_winner_and_consistent_diffs() -> None:
    for game in FULL:
        blue, red = game[5], game[11]
        assert {blue["result"], red["result"]} == {"0", "1"}
        for t in ("10", "15"):
            diff = int(blue[f"goldat{t}"]) - int(red[f"goldat{t}"])
            assert int(blue[f"golddiffat{t}"]) == diff == -int(red[f"golddiffat{t}"])
        assert blue["opp_towers"] == red["towers"]
        for first in ("firstblood", "firstdragon", "firstherald", "firsttower"):
            assert {blue[first], red[first]} == {"0", "1"}
        assert (blue["firstbaron"], red["firstbaron"]) != ("1", "1")
        # Lane opponents: blue top against red top.
        assert int(game[0]["golddiffat15"]) == int(game[0]["goldat15"]) - int(game[6]["goldat15"])


def test_partial_games_have_no_timeline_and_a_missing_player_id() -> None:
    partial = [g for g in GAMES if g[0]["datacompleteness"] == "partial"]
    assert partial, "seed 5 should produce some partial games"
    for game in partial:
        assert all(r["goldat15"] == "" for r in game)
        assert game[4]["playerid"] == ""
        assert game[4]["playername"] != ""


def test_the_winner_depends_on_the_15_minute_lead() -> None:
    big = generate(400, seed=1)
    rows = [big[i + 5] for i in range(0, len(big), 12)]
    rows = [r for r in rows if r["golddiffat15"]]
    ahead = [r["result"] == "1" for r in rows if int(r["golddiffat15"]) > 2000]
    behind = [r["result"] == "1" for r in rows if int(r["golddiffat15"]) < -2000]
    assert sum(ahead) / len(ahead) > 0.7 > 0.3 > sum(behind) / len(behind)


def test_write_csv(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "x.csv"
    assert write_csv(path, 3, seed=2) == 36
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        assert tuple(reader.fieldnames or ()) == COLUMNS
        assert len(list(reader)) == 36
