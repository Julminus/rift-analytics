"""Each SQL query against a recount from the raw CSV in plain pandas.

The recount reads the CSV directly, not through the loader, so a query and the loader
can't share a mistake and still pass.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import Engine, create_engine, text

from rift_analytics import analytics, cli, db, etl
from rift_analytics.fixture import write_csv

pytestmark = pytest.mark.postgres


@pytest.fixture(scope="module")
def raw(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("analytics") / "games.csv"
    write_csv(path, 300, seed=21)
    return path


@pytest.fixture(scope="module")
def loaded(pg_url: str, raw: Path) -> Iterator[Engine]:
    engine = create_engine(pg_url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    db.migrate(pg_url)
    etl.load(engine, etl.prepare(etl.read_csv(raw)))
    yield engine
    engine.dispose()


@pytest.fixture(scope="module")
def csv_rows(raw: Path) -> pd.DataFrame:
    df = pd.read_csv(raw, dtype={"patch": str})
    df["result"] = df["result"].astype(int)
    return df


def teams(df: pd.DataFrame) -> pd.DataFrame:
    return df[df["position"] == "team"]


def test_side_win_rates(loaded: Engine, csv_rows: pd.DataFrame) -> None:
    got = analytics.run(loaded, "side_win_rates").set_index("league")
    blue = teams(csv_rows)[teams(csv_rows)["side"] == "Blue"]
    expected = blue.groupby("league")["result"].agg(["count", "sum"])
    expected.loc["All leagues"] = [len(blue), blue["result"].sum()]
    assert list(got.index)[-1] == "All leagues"
    for league, (n, wins) in expected.iterrows():
        row = got.loc[league]
        assert (row["games"], row["blue_wins"]) == (n, wins)
        p = wins / n
        centre = (p + 1.96**2 / (2 * n)) / (1 + 1.96**2 / n)
        half = 1.96 * math.sqrt(p * (1 - p) / n + 1.96**2 / (4 * n**2)) / (1 + 1.96**2 / n)
        assert float(row["blue_win_rate"]) == pytest.approx(p, abs=5e-5)
        assert float(row["ci95_low"]) == pytest.approx(centre - half, abs=5e-5)
        assert float(row["ci95_high"]) == pytest.approx(centre + half, abs=5e-5)
        assert row["ci95_low"] < row["blue_win_rate"] < row["ci95_high"]


def test_gold_lead_win_rate(loaded: Engine, csv_rows: pd.DataFrame) -> None:
    got = analytics.run(loaded, "gold_lead_win_rate")
    t = teams(csv_rows).dropna(subset=["golddiffat15"])
    bucket = np.clip(np.floor(t["golddiffat15"] / 1000) * 1000, -6000, 5000)
    expected = t.groupby(bucket)["result"].agg(["count", "mean"])
    assert got["team_games"].tolist() == expected["count"].tolist()
    assert got["win_rate"].astype(float).tolist() == pytest.approx(
        expected["mean"].tolist(), abs=5e-5
    )
    # Open outer buckets, closed 1,000-wide inner ones.
    assert pd.isna(got["gold_diff_15_from"].iloc[0])
    assert pd.isna(got["gold_diff_15_to"].iloc[-1])
    inner = got.iloc[1:-1]
    assert ((inner["gold_diff_15_to"] - inner["gold_diff_15_from"]) == 1000).all()
    assert got["team_games"].sum() == len(t)


def check_team_early_game(got: pd.DataFrame, rows: pd.DataFrame) -> None:
    """`got` is the query's output; `rows` the raw CSV rows."""
    t = teams(rows)
    t = t[(t["datacompleteness"] == "complete") & t["golddiffat15"].notna()]
    t = t[t["teamid"].notna()]  # the fixture names every team
    counts = t.groupby("teamid").size()
    keep = counts[counts >= 5].index
    names = t.drop_duplicates("teamid", keep="last").set_index("teamid")["teamname"]
    got = got.set_index("team_name")
    assert set(got.index) == set(names[keep])
    for team in keep:
        mine = t[t["teamid"] == team]
        row = got.loc[names[team]]
        ahead, behind = mine[mine["golddiffat15"] > 0], mine[mine["golddiffat15"] < 0]
        assert row["games"] == len(mine)
        # Postgres rounds .5 away from zero and Python to even: compare within half a unit.
        assert float(row["avg_gold_diff_10"]) == pytest.approx(mine["golddiffat10"].mean(), abs=0.5)
        assert float(row["avg_gold_diff_15"]) == pytest.approx(mine["golddiffat15"].mean(), abs=0.5)
        assert float(row["ahead_at_15_rate"]) == pytest.approx(len(ahead) / len(mine), abs=5e-5)
        assert float(row["win_rate"]) == pytest.approx(mine["result"].mean(), abs=5e-5)
        for col, part in (("win_rate_when_ahead", ahead), ("win_rate_when_behind", behind)):
            if len(part):
                assert float(row[col]) == pytest.approx(part["result"].mean(), abs=5e-5)
            else:
                assert pd.isna(row[col])
    # percent_rank from the averages themselves: 0 for the lowest, 1 for the highest.
    lead = got["avg_gold_diff_15"].astype(float)
    expected = lead.rank(method="min").sub(1).div(max(len(lead) - 1, 1))
    assert got["gold_15_percentile"].astype(float).tolist() == pytest.approx(
        expected.tolist(), abs=5e-5
    )


def test_team_early_game(loaded: Engine, csv_rows: pd.DataFrame) -> None:
    check_team_early_game(analytics.run(loaded, "team_early_game"), csv_rows)


def test_champion_patch(loaded: Engine, csv_rows: pd.DataFrame) -> None:
    got = analytics.run(loaded, "champion_patch").set_index(["patch", "champion_name"])
    players = csv_rows[csv_rows["position"] != "team"]
    games = csv_rows.groupby("patch")["gameid"].nunique()
    picks = players.groupby(["patch", "champion"])["result"].agg(["count", "sum"])
    bans = (
        teams(csv_rows)
        .melt(id_vars=["patch"], value_vars=[f"ban{i}" for i in range(1, 6)])
        .dropna(subset=["value"])
        .groupby(["patch", "value"])
        .size()
    )
    keys = set(picks.index) | set(bans.index)
    assert set(got.index) == keys
    for patch, champ in keys:
        row = got.loc[(patch, champ)]
        n_picks = picks["count"].get((patch, champ), 0)
        n_bans = bans.get((patch, champ), 0)
        assert (row["games"], row["picks"], row["bans"]) == (games[patch], n_picks, n_bans)
        assert float(row["presence"]) == pytest.approx((n_picks + n_bans) / games[patch], abs=5e-5)
        if n_picks:
            assert float(row["win_rate"]) == pytest.approx(
                picks["sum"][(patch, champ)] / n_picks, abs=5e-5
            )
        else:
            assert pd.isna(row["win_rate"])
    assert (got["presence"].astype(float) <= 1).all()
    top = got.reset_index().sort_values(["patch", "presence_rank"]).groupby("patch").first()
    best = got.reset_index().groupby("patch")["presence"].max()
    assert (top["presence"] == best).all()
    # Patches sort by number, not text.
    assert list(dict.fromkeys(got.reset_index()["patch"])) == sorted(games.index, key=lambda p: tuple(map(int, p.split("."))))  # fmt: skip


def check_comebacks(got: pd.DataFrame, rows: pd.DataFrame) -> None:
    t = teams(rows)
    behind = t[t["golddiffat15"] <= -1500]
    won = behind[behind["result"] == 1]
    assert set(got["gameid"].dropna()) == set(won["gameid"])
    assert set(got["league_name"]) == set(behind["league"])  # leagues without a comeback too
    for league, mine_raw in behind.groupby("league"):
        mine = got[got["league_name"] == league]
        assert (mine["league_games_behind"] == len(mine_raw)).all()
        assert float(mine["league_comeback_rate"].iloc[0]) == pytest.approx(
            mine_raw["result"].mean(), abs=5e-5
        )
        if mine_raw["result"].any():
            assert mine["deficit_rank"].tolist() == list(range(1, len(mine) + 1))
            assert mine["gold_diff_15"].is_monotonic_increasing
        else:
            assert len(mine) == 1
            assert mine["gameid"].isna().all()


def test_comebacks(loaded: Engine, csv_rows: pd.DataFrame) -> None:
    check_comebacks(analytics.run(loaded, "comebacks"), csv_rows)


def test_query_command(loaded: Engine, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    url = loaded.url.render_as_string(hide_password=False)
    assert cli.main(["query", "side_win_rates", "--database-url", url]) == 0
    assert "All leagues" in capsys.readouterr().out
    out = tmp_path / "c.csv"
    assert cli.main(["query", "comebacks", "--csv", str(out), "--database-url", url]) == 0
    assert pd.read_csv(out)["deficit_rank"].min() == 1
