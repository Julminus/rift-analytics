"""The Elo ratings shared by the model, the API and scripts/analysis_s18.py."""

import pandas as pd
import pytest

from rift_analytics import elo


def test_ratings_after_continue_from_the_last_game() -> None:
    results = pd.DataFrame(
        {
            "gameid": ["g1", "g2", "g3"],
            "game_date": pd.to_datetime(["2026-01-03", "2026-01-01", "2026-01-02"]),
            "blue": ["a", "a", "b"],
            "red": ["b", "c", "c"],
            "blue_win": [1, 1, 0],
        }
    )
    after = elo.ratings_after(results)
    assert {t: r["games"] for t, r in after.items()} == {"a": 2, "b": 2, "c": 2}
    # Zero-sum: what one team gains its opponent loses.
    assert sum(r["rating"] for r in after.values()) == pytest.approx(
        3 * elo.START, abs=0.02
    )  # rounded to 0.01
    # c lost to a, then beat b; a won both; so a > c > b.
    assert after["a"]["rating"] > after["c"]["rating"] > after["b"]["rating"]
    # Worked by hand (K=20): a 1510 after g2; b loses g3 at expected 0.5144; a wins g1 at 0.5291.
    # A flipped expected-score sign gives c 1499.71 instead, so this pins the formula.
    assert after["a"]["rating"] == pytest.approx(1519.42, abs=0.01)
    assert after["b"]["rating"] == pytest.approx(1480.30, abs=0.01)
    assert after["c"]["rating"] == pytest.approx(1500.29, abs=0.01)
    # The last game (g1, by date) starts from the ratings the first two left.
    before = elo.elo_before(results).set_index("gameid")
    assert before.loc["g2", "elo_diff"] == 0
    assert before.loc["g1", "min_prior_games"] == 1
