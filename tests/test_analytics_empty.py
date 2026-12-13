"""The queries on an empty schema and on edge cases the synthetic data never produces (kept
apart from test_analytics.py, whose module-scoped database the `pg` fixture would wipe)."""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import Engine, text

from rift_analytics import analytics, etl
from rift_analytics.fixture import write_csv

from .conftest import FIXTURE
from .test_analytics import check_comebacks, check_team_early_game


@pytest.mark.postgres
def test_every_query_runs_on_an_empty_schema(pg: Engine) -> None:
    for name in analytics.QUERIES:
        out = analytics.run(pg, name)
        if name == "gold_lead_win_rate":  # every bucket is listed, with 0 games
            assert (len(out), out["team_games"].sum()) == (12, 0)
        else:
            assert out.empty, name


def test_unknown_query() -> None:
    with pytest.raises(ValueError, match="no query 'nope'; there are: champion_patch"):
        analytics.sql("nope")


@pytest.mark.postgres
def test_edge_cases(pg: Engine) -> None:
    raw = pd.read_csv(FIXTURE, dtype={"patch": str})
    first = raw["gameid"].iloc[0]
    raw.loc[raw["gameid"] == first, "patch"] = pd.NA  # a game without a patch
    etl.load(pg, etl.prepare(raw))
    csv_rows = raw.assign(result=raw["result"].astype(int))

    champs = analytics.run(pg, "champion_patch")
    per_patch = raw.dropna(subset=["patch"]).groupby("patch")["gameid"].nunique()
    assert (
        champs.drop_duplicates("patch").set_index("patch")["games"].to_dict() == per_patch.to_dict()
    )

    # FXL North has 5 team-games 1,500+ behind and no comeback: it must still be listed.
    comebacks = analytics.run(pg, "comebacks")
    assert comebacks[comebacks["league_name"] == "FXL North"]["gameid"].isna().all()
    check_comebacks(comebacks, csv_rows)

    # An empty gold bucket is listed with 0 games and no rate (outer buckets emptied here).
    with pg.begin() as conn:
        conn.execute(
            text("update fact_game set golddiffat15 = null where abs(golddiffat15) >= 5000")
        )
    lead = analytics.run(pg, "gold_lead_win_rate")
    assert len(lead) == 12
    assert lead.iloc[[0, -1]]["team_games"].tolist() == [0, 0]
    assert lead.iloc[[0, -1]]["win_rate"].isna().all()


@pytest.mark.postgres
def test_team_edge_cases(pg: Engine, tmp_path: Path) -> None:
    path = tmp_path / "games.csv"
    write_csv(path, 300, seed=21)
    raw = pd.read_csv(path, dtype={"patch": str})
    tied = raw["gameid"].iloc[12]
    raw.loc[(raw["gameid"] == tied) & (raw["position"] == "team"), "golddiffat15"] = (
        0  # neither ahead nor behind
    )
    etl.load(pg, etl.prepare(raw))
    got = analytics.run(pg, "team_early_game")
    assert len(got) > 0
    check_team_early_game(got, raw.assign(result=raw["result"].astype(int)))

    # The 'unknown team' key pools unrelated teams, so team statistics leave it out.
    biggest = got.sort_values("games").iloc[-1]["team_name"]
    with pg.begin() as conn:
        conn.execute(
            text("update dim_team set team_id = 'name:Unknown Team' where team_name = :n"),
            {"n": biggest},
        )
    assert biggest not in set(analytics.run(pg, "team_early_game")["team_name"])


@pytest.mark.postgres
def test_games_without_a_result(pg: Engine, tmp_path: Path) -> None:
    """A game the source gives no result counts in no rate's denominator (it used to count in
    side_win_rates' n, so its interval was too narrow, and in gold_lead_win_rate's and
    comebacks' game counts and champion_patch's win-rate denominator)."""
    path = tmp_path / "games.csv"
    write_csv(path, 300, seed=21)
    raw = pd.read_csv(path, dtype={"patch": str})
    t = raw[raw["position"] == "team"]
    behind = list(t.loc[t["golddiffat15"] <= -1500, "gameid"].unique()[:3])
    other = list(t.loc[~t["gameid"].isin(behind), "gameid"].unique()[:3])
    raw.loc[raw["gameid"].isin(behind + other), "result"] = pd.NA
    etl.load(pg, etl.prepare(raw))
    decided = raw.dropna(subset=["result"]).assign(result=lambda d: d["result"].astype(int))
    blue = decided[(decided["position"] == "team") & (decided["side"] == "Blue")]

    side = analytics.run(pg, "side_win_rates").set_index("league")
    for league, rows in [*blue.groupby("league"), ("All leagues", blue)]:
        n, wins = len(rows), int(rows["result"].sum())
        assert (side.loc[league, "games"], side.loc[league, "blue_wins"]) == (n, wins)
        p = wins / n
        centre = (p + 1.96**2 / (2 * n)) / (1 + 1.96**2 / n)
        half = 1.96 * math.sqrt(p * (1 - p) / n + 1.96**2 / (4 * n**2)) / (1 + 1.96**2 / n)
        assert float(side.loc[league, "ci95_low"]) == pytest.approx(centre - half, abs=5e-5)

    lead = analytics.run(pg, "gold_lead_win_rate")
    decided_teams = decided[decided["position"] == "team"]
    assert lead["team_games"].sum() == decided_teams["golddiffat15"].notna().sum()

    check_comebacks(analytics.run(pg, "comebacks"), decided)

    champs = analytics.run(pg, "champion_patch").set_index(["patch", "champion_name"])
    players = raw[raw["position"] != "team"]
    picks = players.groupby(["patch", "champion"])["result"].agg(["size", "count", "sum"])
    for key, row in picks.iterrows():
        got = champs.loc[key]
        assert got["picks"] == row["size"]  # a pick is a pick, whatever the result
        if row["count"]:
            assert float(got["win_rate"]) == pytest.approx(row["sum"] / row["count"], abs=5e-5)
        else:
            assert pd.isna(got["win_rate"])
