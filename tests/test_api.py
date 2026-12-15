"""The GraphQL API against a real Postgres, through FastAPI's test client."""

from __future__ import annotations

import base64
import json
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import joblib
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text

from rift_analytics import analytics, api, cli, etl, model
from rift_analytics.api import create_app
from rift_analytics.fixture import write_csv

pytestmark = pytest.mark.postgres

GAME = """
query($id: ID!) { game(id: $id) {
  id date league patch lengthSeconds winner { id name }
  blue { side won kills goldDiffAt15 team { id name } opponent { id } bans { name }
         players { participantId position side won champion { name } player { id name } } }
  red { side won team { id } players { participantId } }
} }
"""


@pytest.fixture(scope="module")
def setup(pg_url: str, tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    """300 synthetic games loaded and a model trained on them (once for the module)."""
    from sqlalchemy import create_engine

    from rift_analytics import db

    tmp = tmp_path_factory.mktemp("api")
    engine = create_engine(pg_url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    db.migrate(pg_url)
    write_csv(tmp / "games.csv", 300, seed=41)
    etl.load(engine, etl.prepare(etl.read_csv(tmp / "games.csv")))
    model.train(engine, tmp / "models")
    yield {"url": pg_url, "engine": engine, "model": tmp / "models" / "win15.joblib", "csv": tmp / "games.csv"}  # fmt: skip
    engine.dispose()


@pytest.fixture(scope="module")
def client(setup: dict[str, Any]) -> Iterator[TestClient]:
    with TestClient(create_app(setup["url"], setup["model"])) as c:
        yield c


def gql(client: TestClient, query: str, **variables: Any) -> dict[str, Any]:
    r = client.post("/graphql", json={"query": query, "variables": variables})
    body = r.json()
    assert "errors" not in body, body["errors"]
    return body["data"]


def gql_error(client: TestClient, query: str, **variables: Any) -> str:
    body = client.post("/graphql", json={"query": query, "variables": variables}).json()
    return str(body["errors"][0]["message"])


def scalar(setup: dict[str, Any], sql: str) -> Any:
    with setup["engine"].connect() as conn:
        return conn.execute(text(sql)).scalar_one()


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok", "database": "ok", "model": "loaded"}


def test_health_without_model_or_database(setup: dict[str, Any], tmp_path: Path) -> None:
    with TestClient(create_app(setup["url"], tmp_path / "none.joblib")) as c:
        assert c.get("/health").json()["model"] == "missing"
        error = gql_error(c, "{ predictWinProbability(input: {side: BLUE, goldDiff15: 0, xpDiff15: 0, csDiff15: 0, killDiff15: 0}) { probability } }")  # fmt: skip
        assert "run `rift-analytics train`" in error
    bad = "postgresql+psycopg://nobody:x@127.0.0.1:1/none?connect_timeout=2"
    with TestClient(create_app(bad, setup["model"])) as c:
        r = c.get("/health")
        assert r.status_code == 503
        assert r.json()["status"] == "degraded"
        assert r.json()["database"].startswith("error: ")
        # A database error reaches the client without SQL, host, port or user name.
        message = gql_error(c, "{ games(first: 1) { nodes { id } } }")
        assert message == "internal error"


def test_games_paginate_newest_first_without_gaps(
    client: TestClient, setup: dict[str, Any]
) -> None:
    seen: list[str] = []
    dates: list[str] = []
    after = None
    while True:
        page = gql(client, "query($after: String) { games(first: 40, after: $after) { nodes { id date } pageInfo { hasNextPage endCursor } } }", after=after)["games"]  # fmt: skip
        seen += [g["id"] for g in page["nodes"]]
        dates += [g["date"] for g in page["nodes"]]
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]
    assert (
        len(seen) == len(set(seen)) == scalar(setup, "select count(distinct gameid) from fact_game")
    )
    assert dates == sorted(dates, reverse=True)


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ("first: 0", "first must be between 1 and 100"),
        ("first: 101", "first must be between 1 and 100"),
        ('after: "nonsense"', "invalid cursor"),
        (f'after: "{base64.urlsafe_b64encode(b"key:3").decode()}"', "invalid cursor"),
        (
            f'after: "{base64.urlsafe_b64encode(b"offset:100000000000000000000").decode()}"',
            "invalid cursor",
        ),
        (f'after: "{base64.urlsafe_b64encode("offset:²".encode()).decode()}"', "invalid cursor"),
        ("first: null", "non-null type 'Int!'"),
    ],
)
def test_bad_page_arguments(client: TestClient, args: str, message: str) -> None:
    assert message in gql_error(client, f"{{ games({args}) {{ nodes {{ id }} }} }}")


def test_game_detail_matches_the_source(client: TestClient, setup: dict[str, Any]) -> None:
    raw = pd.read_csv(setup["csv"], dtype={"patch": str})
    gameid = raw["gameid"].iloc[12]
    rows = raw[raw["gameid"] == gameid]
    blue = rows[(rows["side"] == "Blue") & (rows["position"] == "team")].iloc[0]
    red = rows[(rows["side"] == "Red") & (rows["position"] == "team")].iloc[0]
    g = gql(client, GAME, id=gameid)["game"]
    assert (g["id"], g["league"], g["patch"]) == (gameid, blue["league"], blue["patch"])
    assert g["date"] == pd.Timestamp(blue["date"]).isoformat()
    assert g["blue"]["team"]["id"] == blue["teamid"]
    assert g["blue"]["opponent"]["id"] == g["red"]["team"]["id"] == red["teamid"]
    assert g["blue"]["won"] is bool(blue["result"])
    assert g["winner"]["id"] == (blue if blue["result"] else red)["teamid"]
    assert [b["name"] for b in g["blue"]["bans"]] == [blue[f"ban{i}"] for i in range(1, 6)]
    assert [p["participantId"] for p in g["blue"]["players"]] == [1, 2, 3, 4, 5]
    assert [p["participantId"] for p in g["red"]["players"]] == [6, 7, 8, 9, 10]
    players = rows[(rows["side"] == "Blue") & (rows["position"] != "team")]
    assert [p["champion"]["name"] for p in g["blue"]["players"]] == players["champion"].tolist()
    assert {p["side"] for p in g["blue"]["players"]} == {"BLUE"}


def test_unknown_ids_are_null(client: TestClient) -> None:
    assert gql(client, '{ game(id: "nope") { id } team(id: "nope") { id } player(id: "nope") { id } }') == {"game": None, "team": None, "player": None}  # fmt: skip


def test_teams_by_league_with_records(client: TestClient, setup: dict[str, Any]) -> None:
    teams = gql(client, '{ teams(first: 100, league: "FXL Cup") { nodes { id name record { games wins winRate } } } }')["teams"]["nodes"]  # fmt: skip
    assert teams
    assert all(t["name"].startswith("FX Cup") for t in teams)
    assert [t["name"] for t in teams] == sorted(t["name"] for t in teams)
    t = teams[0]
    games = scalar(setup, f"select count(*) from fact_game join dim_team using (team_key) where team_id = '{t['id']}'")  # fmt: skip
    wins = scalar(setup, f"select count(*) from fact_game join dim_team using (team_key) where team_id = '{t['id']}' and result")  # fmt: skip
    assert (t["record"]["games"], t["record"]["wins"]) == (games, wins)
    assert t["record"]["winRate"] == round(wins / games, 4)
    one = gql(client, "query($id: ID!) { team(id: $id) { name games(first: 3) { nodes { side game { id } } pageInfo { hasNextPage } } } }", id=t["id"])["team"]  # fmt: skip
    assert one["name"] == t["name"]
    assert len(one["games"]["nodes"]) == 3
    assert one["games"]["pageInfo"]["hasNextPage"] is True


def test_record_leaves_out_a_game_without_a_result(
    client: TestClient, setup: dict[str, Any]
) -> None:
    # it used to count in `games`, so winRate (wins / games) came out too low
    query = "{ teams(first: 1) { nodes { id record { games wins winRate } } } }"
    before = gql(client, query)["teams"]["nodes"][0]
    team = before["id"]
    won = scalar(setup, f"select min(gameid) from fact_game join dim_team using (team_key) where team_id = '{team}' and result")  # fmt: skip
    game = {"g": won}
    with setup["engine"].begin() as conn:
        sides = conn.execute(text("select side, result from fact_game where gameid = :g"), game).all()  # fmt: skip
        conn.execute(text("update fact_game set result = null where gameid = :g"), game)
    try:
        record = gql(client, query)["teams"]["nodes"][0]["record"]
    finally:  # the module's other tests share this database
        with setup["engine"].begin() as conn:
            for side, result in sides:
                conn.execute(
                    text("update fact_game set result = :r where gameid = :g and side = :s"),
                    {**game, "r": result, "s": side},
                )
    games, wins = before["record"]["games"] - 1, before["record"]["wins"] - 1
    assert (record["games"], record["wins"]) == (games, wins)
    assert record["winRate"] == round(wins / games, 4)


def test_player_search_is_literal(client: TestClient) -> None:
    some = gql(client, '{ players(first: 5, search: "FX_00") { nodes { id name } } }')["players"]["nodes"]  # fmt: skip
    assert some
    assert all("fx_00" in p["name"].lower() for p in some)
    # % and _ are matched as characters, not as SQL wildcards.
    assert gql(client, '{ players(first: 5, search: "%") { nodes { id } } }')["players"]["nodes"] == []  # fmt: skip
    assert gql(client, '{ players(first: 5, search: "fx_0_") { nodes { id } } }')["players"]["nodes"] == []  # fmt: skip
    p = some[0]
    games = gql(client, "query($id: ID!) { player(id: $id) { games(first: 100) { nodes { game { id } champion { name } } } } }", id=p["id"])["player"]["games"]["nodes"]  # fmt: skip
    assert games


def test_champion_meta_is_the_sql_file(client: TestClient, setup: dict[str, Any]) -> None:
    expected = analytics.run(setup["engine"], "champion_patch")
    expected = expected[expected["patch"] == "14.05"]
    got = gql(client, '{ championMeta(patch: "14.05", first: 100) { nodes { champion { name } picks bans presence winRate presenceRank } pageInfo { hasNextPage } } }')["championMeta"]  # fmt: skip
    assert got["pageInfo"]["hasNextPage"] is False
    assert [n["champion"]["name"] for n in got["nodes"]] == expected["champion_name"].tolist()
    assert [n["presenceRank"] for n in got["nodes"]] == expected["presence_rank"].tolist()
    page = gql(client, '{ championMeta(patch: "14.05", first: 3) { nodes { champion { name } } pageInfo { hasNextPage endCursor } } }')["championMeta"]  # fmt: skip
    assert page["pageInfo"]["hasNextPage"] is True
    assert [n["champion"]["name"] for n in page["nodes"]] == expected["champion_name"].tolist()[:3]
    assert gql(client, '{ championMeta(patch: "99.99") { nodes { presence } } }')["championMeta"]["nodes"] == []  # fmt: skip


def test_patches_in_play_order(client: TestClient) -> None:
    patches = gql(client, "{ patches { patch games } }")["patches"]
    assert [p["patch"] for p in patches] == [f"14.{i:02d}" for i in range(1, 11)]
    assert sum(p["games"] for p in patches) == 300


def test_predict(client: TestClient, setup: dict[str, Any]) -> None:
    m = joblib.load(setup["model"])
    diffs = {"gold_diff_15": 2500.0, "xp_diff_15": 1500.0, "cs_diff_15": 15.0, "kill_diff_15": 2.0}
    q = "query($side: Side!) { predictWinProbability(input: {side: $side, goldDiff15: 2500, xpDiff15: 1500, csDiff15: 15, killDiff15: 2}) { side probability model trainedOnPatches } }"  # fmt: skip
    for side, name in (("BLUE", "Blue"), ("RED", "Red")):
        got = gql(client, q, side=side)["predictWinProbability"]
        assert got["side"] == side
        assert got["probability"] == round(model.win_probability(m, name, diffs), 4)
        assert got["probability"] > 0.5
        assert got["trainedOnPatches"][0] == "14.01"


def test_no_n_plus_one(client: TestClient) -> None:
    """The statements a page of games costs don't grow with the page size."""
    statements: list[str] = []

    def count(conn: Any, cursor: Any, statement: str, *args: Any) -> None:
        statements.append(statement)

    sync_engine = client.app.state.engine.sync_engine  # type: ignore[attr-defined]
    event.listen(sync_engine, "before_cursor_execute", count)
    try:
        q = """query($n: Int!) { games(first: $n) { nodes { league patch winner { name }
          blue { team { name record { wins } } opponent { name } bans { name }
                 players { champion { name } player { name } } }
          red { team { name } players { champion { name } } } } } }"""
        costs = []
        for n in (2, 20, 60):
            statements.clear()
            assert len(gql(client, q, n=n)["games"]["nodes"]) == n
            costs.append(len([s for s in statements if s.lstrip().lower().startswith("select")]))
    finally:
        event.remove(sync_engine, "before_cursor_execute", count)
    # Resolved one by one, 60 games would cost hundreds of statements (teams, players,
    # champions and bans per game); with the loaders it is a small constant.
    assert max(costs) <= 10, costs


def test_serve_command(monkeypatch: pytest.MonkeyPatch, setup: dict[str, Any]) -> None:
    import uvicorn

    calls: list[dict[str, Any]] = []
    for var in ("RIFT_DATABASE_URL", "RIFT_MODEL_PATH"):
        # setenv records the variable's state (set or not), so undo restores it; delenv
        # on an unset variable records nothing and the values serve sets would leak.
        monkeypatch.setenv(var, "")
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: calls.append({"app": app, **kw}))
    assert cli.main(["serve", "--port", "8123", "--model", str(setup["model"]), "--database-url", setup["url"]]) == 0  # fmt: skip
    assert calls[0]["port"] == 8123
    assert calls[0]["host"] == "127.0.0.1"
    # An import string and a factory, so --workers can start the app in each process.
    assert (calls[0]["app"], calls[0]["factory"], calls[0]["workers"]) == (
        "rift_analytics.api:create_app",
        True,
        1,
    )
    import os

    assert os.environ["RIFT_MODEL_PATH"] == str(setup["model"])
    # psycopg's async mode needs a selector loop; uvicorn would pick Proactor on Windows.
    assert calls[0]["loop"] == "asyncio:SelectorEventLoop"


def test_graphql_path_answers_without_a_redirect(client: TestClient) -> None:
    r = client.post("/graphql", json={"query": "{ patches { patch } }"}, follow_redirects=False)
    assert r.status_code == 200


def test_games_filters(client: TestClient, setup: dict[str, Any]) -> None:
    q = 'query($l: String, $p: String) { games(first: 100, league: $l, patch: $p) { nodes { league patch } } }'  # fmt: skip
    games = gql(client, q, l="FXL South", p="14.03")["games"]["nodes"]
    assert games
    assert {(g["league"], g["patch"]) for g in games} == {("FXL South", "14.03")}
    expected = scalar(setup, "select count(distinct gameid) from fact_game join dim_league using (league_key) join dim_patch using (patch_key) where league_name = 'FXL South' and patch = '14.03'")  # fmt: skip
    assert len(games) == expected


def statements_for(client: TestClient, query: str, **variables: Any) -> int:
    seen: list[str] = []

    def count(conn: Any, cursor: Any, statement: str, *args: Any) -> None:
        seen.append(statement)

    sync_engine = client.app.state.engine.sync_engine  # type: ignore[attr-defined]
    event.listen(sync_engine, "before_cursor_execute", count)
    try:
        gql(client, query, **variables)
    finally:
        event.remove(sync_engine, "before_cursor_execute", count)
    return len([s for s in seen if s.lstrip().lower().startswith("select")])


@pytest.mark.parametrize(
    "query",
    [
        "query($n: Int!) { teams(first: $n) { nodes { games(first: 5) { nodes { side won game { id } } } } } }",
        "query($n: Int!) { players(first: $n) { nodes { games(first: 5) { nodes { kills champion { name } game { id } } } } } }",
    ],
)
def test_a_team_or_players_games_are_batched(client: TestClient, query: str) -> None:
    assert statements_for(client, query, n=2) == statements_for(client, query, n=30)


def test_team_games_pages_match_the_database(client: TestClient, setup: dict[str, Any]) -> None:
    team_id = scalar(setup, "select team_id from dim_team order by team_key limit 1")
    expected = [
        r[0]
        for r in setup["engine"]
        .connect()
        .execute(
            text(
                f"select gameid from fact_game join dim_team using (team_key) where team_id = '{team_id}' order by game_date desc, gameid"
            )
        )
        .all()
    ]
    seen: list[str] = []
    after = None
    while True:
        page = gql(
            client,
            "query($id: ID!, $after: String) { team(id: $id) { games(first: 7, after: $after) { nodes { game { id } } pageInfo { hasNextPage endCursor } } } }",
            id=team_id,
            after=after,
        )["team"]["games"]
        seen += [n["game"]["id"] for n in page["nodes"]]
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]
    assert seen == expected
    # Two windows in one request (different `first`) are each right.
    two = gql(
        client,
        "query($id: ID!) { team(id: $id) { a: games(first: 2) { nodes { game { id } } } b: games(first: 4) { nodes { game { id } } } } }",
        id=team_id,
    )["team"]
    assert [n["game"]["id"] for n in two["a"]["nodes"]] == expected[:2]
    assert [n["game"]["id"] for n in two["b"]["nodes"]] == expected[:4]


def test_the_part_that_crosses_the_budget_is_refused(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from rift_analytics import api

    # 300 games can't fill 20,000 rows (repeated keys come from the loaders' cache), so the
    # test lowers the budget below what this query costs here (about 16,000 rows).
    monkeypatch.setattr(api, "MAX_ROWS", 5_000)
    huge = "{ teams(first: 100) { nodes { games(first: 100) { nodes { players { player { games(first: 100) { nodes { kills } } } } } } } } }"
    body = client.post("/graphql", json={"query": huge}).json()
    assert "query too large" in str(body["errors"])
    monkeypatch.undo()
    # Normal queries fit easily.
    gql(
        client,
        "{ games(first: 100) { nodes { blue { players { champion { name } } } red { players { champion { name } } } } } }",
    )


def test_internal_errors_hide_the_sql(client: TestClient) -> None:
    # Postgres rejects a NUL in text: a database error, whose message names the SQL.
    message = gql_error(client, "query($id: ID!) { team(id: $id) { id } }", id="a\x00b")
    assert message == "internal error"


def test_a_game_without_a_result_has_no_winner(client: TestClient, setup: dict[str, Any]) -> None:
    gameid = scalar(setup, "select min(gameid) from fact_game")
    with setup["engine"].connect() as conn:
        before = conn.execute(
            text(f"select side, result from fact_game where gameid = '{gameid}'")
        ).all()
    with setup["engine"].begin() as conn:
        conn.execute(text(f"update fact_game set result = null where gameid = '{gameid}'"))
    try:
        g = gql(
            client,
            "query($id: ID!) { game(id: $id) { winner { id } blue { won } red { won } } }",
            id=gameid,
        )["game"]
        assert g == {"winner": None, "blue": {"won": None}, "red": {"won": None}}
    finally:
        with setup["engine"].begin() as conn:  # put it back for the other tests
            for side, result in before:
                conn.execute(
                    text("update fact_game set result = :r where gameid = :g and side = :s"),
                    {"r": result, "g": gameid, "s": side},
                )


@pytest.mark.parametrize(
    "field",
    [
        'championMeta(patch: "14.05", first: 1) { nodes { presence } }',
        "patches { patch }",
    ],
)
def test_aliases_count_against_the_budget(client: TestClient, field: str) -> None:
    # Each alias runs its own aggregate (charged 100 rows); 250 of them must be refused.
    many = "{ " + " ".join(f"a{i}: {field}" for i in range(250)) + " }"
    body = client.post("/graphql", json={"query": many}).json()
    assert "query too large" in str(body["errors"])


def test_a_hundred_teams_with_a_hundred_games_fit(client: TestClient) -> None:
    gql(client, "{ teams(first: 100) { nodes { games(first: 100) { nodes { won } } } } }")
    # The fixture has 18 teams, so the query above costs ~1,900 rows; charge the full
    # 100 x 100 page (101 for the teams page, 101 per team's games) to pin the budget.
    api.Budget().spend(101 + 100 * 101)


PREDICT_TEAMS = "query($side: Side!, $blue: ID, $red: ID) { predictWinProbability(input: {side: $side, goldDiff15: 1000, xpDiff15: 500, csDiff15: 5, killDiff15: 1, blueTeam: $blue, redTeam: $red}) { side probability model eloDiff } }"  # fmt: skip


def elo_model(setup: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
    path = setup["model"].with_name("win15_elo.joblib")
    return joblib.load(path), json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))


def test_predict_with_teams_uses_their_ratings(client: TestClient, setup: dict[str, Any]) -> None:
    m, meta = elo_model(setup)
    rated = sorted(meta["teams"].items(), key=lambda t: t[1]["rating"])
    (weak, w), (strong, s) = rated[0], rated[-1]
    assert min(w["games"], s["games"]) >= meta["min_prior_games"]
    diffs = {"gold_diff_15": 1000.0, "xp_diff_15": 500.0, "cs_diff_15": 5.0, "kill_diff_15": 1.0}
    for side, name, gap in (("BLUE", "Blue", s["rating"] - w["rating"]), ("RED", "Red", w["rating"] - s["rating"])):  # fmt: skip
        got = gql(client, PREDICT_TEAMS, side=side, blue=strong, red=weak)["predictWinProbability"]
        assert got["model"] == "logistic_regression_elo"
        assert got["eloDiff"] == round(gap, 2)
        want = model.win_probability(m, name, diffs | {"elo_diff": gap}, model.ELO_FEATURES)
        assert got["probability"] == round(want, 4)
    # The stronger team is likelier to win from the same state than the weaker one would be.
    as_strong = gql(client, PREDICT_TEAMS, side="BLUE", blue=strong, red=weak)
    as_weak = gql(client, PREDICT_TEAMS, side="BLUE", blue=weak, red=strong)
    assert as_strong["predictWinProbability"]["probability"] > as_weak["predictWinProbability"]["probability"]  # fmt: skip
    # The same from Red's side, so a sign slip on the Red path can't hide behind `want` above.
    red_strong = gql(client, PREDICT_TEAMS, side="RED", blue=weak, red=strong)
    red_weak = gql(client, PREDICT_TEAMS, side="RED", blue=strong, red=weak)
    assert red_strong["predictWinProbability"]["probability"] > red_weak["predictWinProbability"]["probability"]  # fmt: skip
    # Without teams: the main model, as before.
    plain = gql(client, PREDICT_TEAMS, side="BLUE")["predictWinProbability"]
    assert plain["eloDiff"] is None
    assert plain["model"] != "logistic_regression_elo"


def test_predict_with_teams_errors(client: TestClient, setup: dict[str, Any], tmp_path: Path) -> None:  # fmt: skip
    _, meta = elo_model(setup)
    a, b = list(meta["teams"])[:2]
    assert "both blueTeam and redTeam" in gql_error(client, PREDICT_TEAMS, side="BLUE", blue=a)
    assert "different teams" in gql_error(client, PREDICT_TEAMS, side="BLUE", blue=a, red=a)
    assert "unknown team 'nope'" in gql_error(client, PREDICT_TEAMS, side="BLUE", blue=a, red="nope")  # fmt: skip
    # A model folder with a team below the minimum, and one without the Elo model.
    for f in ("win15.joblib", "win15.json", "win15_elo.joblib"):
        (tmp_path / f).write_bytes(setup["model"].with_name(f).read_bytes())
    meta["teams"][b]["games"] = 3
    (tmp_path / "win15_elo.json").write_text(json.dumps(meta), encoding="utf-8")
    with TestClient(create_app(setup["url"], tmp_path / "win15.joblib")) as c:
        assert f"team {b!r} has 3 games" in gql_error(c, PREDICT_TEAMS, side="RED", blue=a, red=b)
        (tmp_path / "win15_elo.json").unlink()
    with TestClient(create_app(setup["url"], tmp_path / "win15.joblib")) as c:
        assert "no team-strength variant" in gql_error(c, PREDICT_TEAMS, side="RED", blue=a, red=b)
        assert gql(c, PREDICT_TEAMS, side="RED")["predictWinProbability"]["eloDiff"] is None


TEAM_ELO = "query($id: ID!) { team(id: $id) { name elo { rating games rated asOf } } }"


def test_team_elo_is_the_saved_rating(client: TestClient, setup: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    _, meta = elo_model(setup)
    rated = [t for t, r in meta["teams"].items() if r["games"] >= meta["min_prior_games"]]
    a, b, d = rated[:3]
    saved = meta["teams"][a]
    got = gql(client, TEAM_ELO, id=a)["team"]
    assert got["name"] == saved["name"]  # train saves each team's name, dim_team's
    as_of = datetime.fromisoformat(meta["ratings_after"]).isoformat()
    assert got["elo"] == {"rating": saved["rating"], "games": saved["games"], "rated": True, "asOf": as_of}  # fmt: skip
    # Read from memory: a page of teams with their ratings costs no more statements.
    with_elo = "{ teams(first: 30) { nodes { elo { rating } } } }"
    assert statements_for(client, with_elo) == statements_for(client, "{ teams(first: 30) { nodes { id } } }")  # fmt: skip
    # Nor any rows: a budget of exactly the page (11 rows) still fits it.
    monkeypatch.setattr(api, "MAX_ROWS", 11)
    assert len(gql(client, "{ teams(first: 10) { nodes { elo { rating } } } }")["teams"]["nodes"]) == 10  # fmt: skip
    monkeypatch.undo()
    # An older file without names still loads; a team under the minimum isn't rated, one at
    # it is; a team missing from the ratings, or no Elo model at all, has none.
    for f in ("win15.joblib", "win15.json", "win15_elo.joblib"):
        (tmp_path / f).write_bytes(setup["model"].with_name(f).read_bytes())
    for r in meta["teams"].values():
        del r["name"]
    meta["teams"][a]["games"] = meta["min_prior_games"] - 1
    meta["teams"][d]["games"] = meta["min_prior_games"]
    del meta["teams"][b]
    (tmp_path / "win15_elo.json").write_text(json.dumps(meta), encoding="utf-8")
    with TestClient(create_app(setup["url"], tmp_path / "win15.joblib")) as c:
        assert gql(c, TEAM_ELO, id=a)["team"]["elo"]["rated"] is False
        assert gql(c, TEAM_ELO, id=b)["team"]["elo"] is None
        assert gql(c, TEAM_ELO, id=d)["team"]["elo"]["rated"] is True
        (tmp_path / "win15_elo.json").unlink()
    with TestClient(create_app(setup["url"], tmp_path / "win15.joblib")) as c:
        assert gql(c, TEAM_ELO, id=d)["team"]["elo"] is None
