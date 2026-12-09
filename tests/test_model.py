from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest
from sqlalchemy import Engine

from rift_analytics import cli, etl, model
from rift_analytics.fixture import write_csv


def games_frame(patches: list[str], per_patch: int = 10) -> pd.DataFrame:
    rows = []
    for i, patch in enumerate(patches):
        major, _, minor = patch.partition(".")
        for j in range(per_patch):
            rows.append(
                {
                    "gameid": f"g{i}-{j}",
                    "game_date": pd.Timestamp("2024-01-01") + pd.Timedelta(days=7 * i + j % 7),
                    "patch": patch,
                    "major": int(major) if minor.isdigit() else None,
                    "minor": int(minor) if minor.isdigit() else None,
                    **dict.fromkeys(model.FEATURES, 0.0),
                    "blue_win": j % 2,
                }
            )
    return pd.DataFrame(rows)


def test_time_split_holds_out_the_newest_patches_whole() -> None:
    # Listed out of order, and 14.10 must sort after 14.9.
    g = games_frame(["14.10", "14.2", "14.9", "14.1", "14.3"])
    split = model.time_split(g, test_share=0.2)
    assert split.test_patches == ["14.10"]
    assert split.train_patches == ["14.1", "14.2", "14.3", "14.9"]
    assert set(split.train["patch"]).isdisjoint(split.test["patch"])
    assert len(split.train) + len(split.test) == len(g)


def test_time_split_takes_patches_until_the_share_is_reached() -> None:
    split = model.time_split(games_frame(["1.1", "1.2", "1.3", "1.4", "1.5"]), test_share=0.3)
    assert split.test_patches == ["1.4", "1.5"]  # 20% isn't enough, 40% is
    assert len(split.test) / (len(split.test) + len(split.train)) >= 0.3


def test_time_split_orders_odd_patches_by_date() -> None:
    g = games_frame(["14.1", "14.2", "25.S1.1"])
    g.loc[g["patch"] == "14.2", "patch"] = None  # a game without a patch
    split = model.time_split(g, test_share=0.2)
    assert split.test_patches == ["25.S1.1"]
    assert "unknown" in split.train_patches


@pytest.mark.parametrize("share", [0, 1, -0.5, 1.5])
def test_time_split_rejects_bad_shares(share: float) -> None:
    with pytest.raises(ValueError, match="test_share must be between 0 and 1"):
        model.time_split(games_frame(["1.1", "1.2"]), share)


def test_time_split_needs_more_than_one_patch() -> None:
    with pytest.raises(ValueError, match="without using every patch"):
        model.time_split(games_frame(["1.1"]), 0.2)


def test_evaluate() -> None:
    y = np.array([0, 0, 1, 1])
    perfect = model.evaluate(y, np.array([0.01, 0.02, 0.98, 0.99]))
    assert perfect["roc_auc"] == 1.0
    assert perfect["accuracy"] == 1.0
    assert perfect["log_loss"] < 0.03
    coin = model.evaluate(y, np.full(4, 0.5))
    assert coin["log_loss"] == pytest.approx(np.log(2), abs=1e-4)
    assert coin["brier"] == 0.25
    assert coin["calibration"] == [{"bin": "0.5-0.6", "games": 4, "mean_predicted": 0.5, "observed": 0.5}]  # fmt: skip
    # One class only: no AUC, but the rest still works.
    assert model.evaluate(np.array([1, 1]), np.array([0.6, 0.7]))["roc_auc"] is None


@pytest.fixture
def trained(pg: Engine, tmp_path: Path) -> tuple[Engine, Path, model.TrainResult]:
    path = tmp_path / "games.csv"
    write_csv(path, 400, seed=31)
    etl.load(pg, etl.prepare(etl.read_csv(path)))
    uri = "sqlite:///" + (tmp_path / "mlruns.db").as_posix()
    result = model.train(pg, tmp_path / "models", tracking_uri=uri)
    return pg, tmp_path, result


@pytest.mark.postgres
def test_load_games_matches_the_csv(pg: Engine, tmp_path: Path) -> None:
    path = tmp_path / "games.csv"
    write_csv(path, 60, seed=32)
    etl.load(pg, etl.prepare(etl.read_csv(path)))
    raw = pd.read_csv(path)
    teams = raw[(raw["position"] == "team") & (raw["datacompleteness"] == "complete")]
    blue = teams[teams["side"] == "Blue"].set_index("gameid")
    red = teams[teams["side"] == "Red"].set_index("gameid")
    got = model.load_games(pg).set_index("gameid")
    assert set(got.index) == set(blue.index)
    blue, red = blue.loc[got.index], red.loc[got.index]
    assert (got["gold_diff_15"] == blue["golddiffat15"]).all()
    assert (got["kill_diff_15"] == blue["killsat15"] - red["killsat15"]).all()
    assert (got["blue_win"] == blue["result"]).all()
    assert got["game_date"].is_monotonic_increasing


@pytest.mark.postgres
def test_train_end_to_end(trained: tuple[Engine, Path, model.TrainResult]) -> None:
    _, tmp, result = trained
    assert result.train_games + result.test_games == result.games
    assert set(result.train_patches).isdisjoint(result.test_patches)
    assert result.chosen == min(result.models, key=lambda n: result.models[n]["log_loss"])
    for metrics in result.models.values():
        # The synthetic winner depends on the gold lead, so both models must beat the base rate.
        assert metrics["log_loss"] < result.baseline["log_loss"]
        assert metrics["roc_auc"] > 0.75
        assert sum(b["games"] for b in metrics["calibration"]) == result.test_games
    meta = json.loads((tmp / "models" / "win15.json").read_text(encoding="utf-8"))
    assert meta["model"] == result.chosen
    assert meta["features"] == list(model.FEATURES)
    assert (tmp / "models" / "calibration.png").stat().st_size > 10_000

    import mlflow

    mlflow.set_tracking_uri("sqlite:///" + (tmp / "mlruns.db").as_posix())
    runs = mlflow.search_runs(experiment_names=["win-probability-15"])
    assert set(runs["tags.mlflow.runName"]) == set(result.models)
    assert set(runs["run_id"]) == set(result.mlflow_run_ids.values())
    chosen = runs[runs["tags.chosen"] == "true"]
    assert chosen["tags.mlflow.runName"].tolist() == [result.chosen]
    assert float(chosen["metrics.log_loss"].iloc[0]) == result.models[result.chosen]["log_loss"]
    artifacts = {a.path for a in mlflow.MlflowClient().list_artifacts(chosen["run_id"].iloc[0], "model")}  # fmt: skip
    assert artifacts == {f"model/{result.chosen}.joblib"}


@pytest.mark.postgres
def test_win_probability(trained: tuple[Engine, Path, model.TrainResult]) -> None:
    _, tmp, _ = trained
    m = joblib.load(tmp / "models" / "win15.joblib")
    even = dict.fromkeys(model.FEATURES, 0.0)
    ahead = {"gold_diff_15": 3000.0, "xp_diff_15": 2000.0, "cs_diff_15": 20.0, "kill_diff_15": 3.0}
    behind = {k: -v for k, v in ahead.items()}
    p = model.win_probability
    assert p(m, "Blue", ahead) > p(m, "Blue", even) > p(m, "Blue", behind)
    # Red with a lead is blue with the same deficit, seen from the other side.
    assert p(m, "Red", ahead) == pytest.approx(1 - p(m, "Blue", behind))
    assert 0 < p(m, "Red", behind) < 0.5 < p(m, "Red", ahead) < 1
    with pytest.raises(ValueError, match="side must be"):
        p(m, "Purple", even)
    with pytest.raises(ValueError, match="missing feature"):
        p(m, "Blue", {"gold_diff_15": 1.0})


@pytest.mark.postgres
def test_train_needs_games(pg: Engine, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="training needs at least 50"):
        model.train(pg, tmp_path)


@pytest.mark.postgres
def test_train_command(pg: Engine, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "games.csv"
    write_csv(path, 200, seed=33)
    etl.load(pg, etl.prepare(etl.read_csv(path)))
    url = pg.url.render_as_string(hide_password=False)
    uri = "sqlite:///" + (tmp_path / "mlruns.db").as_posix()
    report = tmp_path / "out" / "model.json"
    args = ["train", "--out", str(tmp_path / "m"), "--tracking-uri", uri, "--json", str(report)]
    assert cli.main([*args, "--database-url", url]) == 0
    line = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert set(line) == {"test_games", "chosen", "logistic_regression", "lightgbm"}
    assert json.loads(report.read_text(encoding="utf-8"))["chosen"] == line["chosen"]
