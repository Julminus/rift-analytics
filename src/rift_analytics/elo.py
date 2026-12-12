"""Team strength: an Elo rating for every team, replayed over every game with a result.

Start at 1,500; after each game the winner gains K * (1 - expected) and the loser loses the
same; no side advantage, no margin of victory, one pool for every league, games in date
order. K = 20 and the 10-game minimum are the values pre-registered in
docs/prereg-s18b-team-strength.md and used in ANALYSIS.md section 6
(scripts/analysis_s18.py); the model's team-strength variant uses the same ones.
"""

from __future__ import annotations

from typing import Any

import pandas as pd
from sqlalchemy import Engine, text

K = 20
START = 1500.0
MIN_PRIOR_GAMES = 10  # a team's rating counts only after this many games

# Every game with a result, partial ones too: a rating should see all of a team's games.
RESULTS_SQL = """
select b.gameid, b.game_date, bt.team_id as blue, rt.team_id as red, b.result::int as blue_win
from fact_game as b
join fact_game as r on r.gameid = b.gameid and r.side = 'Red'
join dim_team as bt on bt.team_key = b.team_key
join dim_team as rt on rt.team_key = r.team_key
where b.side = 'Blue' and b.result is not null
order by b.game_date, b.gameid
"""


def load_results(engine: Engine) -> pd.DataFrame:
    """One row per game with a result: gameid, game_date, blue and red team ids, blue_win."""
    with engine.connect() as conn:
        return pd.read_sql_query(text(RESULTS_SQL), conn)


def _replay(
    results: pd.DataFrame, k: float
) -> tuple[pd.DataFrame, dict[Any, float], dict[Any, int]]:
    if "game_date" in results:  # chronology is the whole point; don't trust the caller's order
        results = results.sort_values(["game_date", "gameid"], kind="stable")
    rating: dict[Any, float] = {}
    played: dict[Any, int] = {}
    rows = []
    for gid, blue, red, won in results[["gameid", "blue", "red", "blue_win"]].itertuples(
        index=False
    ):
        rb, rr = rating.get(blue, START), rating.get(red, START)
        rows.append((gid, rb - rr, min(played.get(blue, 0), played.get(red, 0))))
        delta = k * (won - 1 / (1 + 10 ** (-(rb - rr) / 400)))
        rating[blue], rating[red] = rb + delta, rr - delta
        played[blue], played[red] = played.get(blue, 0) + 1, played.get(red, 0) + 1
    before = pd.DataFrame(rows, columns=["gameid", "elo_diff", "min_prior_games"])
    return before, rating, played


def elo_before(results: pd.DataFrame, k: float = K) -> pd.DataFrame:
    """Each game's blue-minus-red rating difference before it was played, and the fewer of
    the two teams' prior game counts."""
    return _replay(results, k)[0]


def ratings_after(results: pd.DataFrame, k: float = K) -> dict[str, dict[str, float]]:
    """Every team's rating and game count after the last game: what a next game starts from."""
    _, rating, played = _replay(results, k)
    return {str(t): {"rating": round(r, 2), "games": played[t]} for t, r in rating.items()}
