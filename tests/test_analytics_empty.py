"""The queries on an empty schema and on edge cases the synthetic data never produces (kept
apart from test_analytics.py, whose module-scoped database the `pg` fixture would wipe)."""

from __future__ import annotations

import pandas as pd
import pytest
from sqlalchemy import Engine, text

from rift_analytics import analytics, etl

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
    raw.loc[
        (raw["gameid"] == raw["gameid"].iloc[12]) & (raw["position"] == "team"), "golddiffat15"
    ] = 0
    etl.load(pg, etl.prepare(raw))
    csv_rows = raw.assign(result=raw["result"].astype(int))

    champs = analytics.run(pg, "champion_patch")
    per_patch = raw.dropna(subset=["patch"]).groupby("patch")["gameid"].nunique()
    assert (
        champs.drop_duplicates("patch").set_index("patch")["games"].to_dict() == per_patch.to_dict()
    )

    check_team_early_game(analytics.run(pg, "team_early_game"), csv_rows)
    check_comebacks(analytics.run(pg, "comebacks"), csv_rows)

    # The 'unknown team' key pools unrelated teams, so team statistics leave it out.
    with pg.begin() as conn:
        conn.execute(
            text(
                "update dim_team set team_id = 'name:unknown team', team_name = 'unknown team' where team_key = (select min(team_key) from dim_team)"
            )
        )
    assert "unknown team" not in set(analytics.run(pg, "team_early_game")["team_name"])

    # An empty gold bucket is listed with 0 games and no rate (outer buckets emptied here).
    with pg.begin() as conn:
        conn.execute(
            text("update fact_game set golddiffat15 = null where abs(golddiffat15) >= 5000")
        )
    lead = analytics.run(pg, "gold_lead_win_rate")
    assert len(lead) == 12
    assert lead.iloc[[0, -1]]["team_games"].tolist() == [0, 0]
    assert lead.iloc[[0, -1]]["win_rate"].isna().all()
