from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import Engine

from rift_analytics import cli, oracles_elixir

from .conftest import FIXTURE, count


def test_fixture_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "f.csv"
    assert cli.main(["fixture", "--games", "4", "--out", str(out)]) == 0
    assert "wrote 48 rows (4 games)" in capsys.readouterr().out
    assert out.exists()


def test_fetch_failure_exits_1(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    def boom(year: int, dest: Path) -> Path:
        raise oracles_elixir.FetchError("quota")

    monkeypatch.setattr(cli, "fetch_year", boom)
    assert cli.main(["fetch", "2026", "--out", str(tmp_path)]) == 1
    assert "error: quota" in capsys.readouterr().err


def test_fetch_success(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    monkeypatch.setattr(cli, "fetch_year", lambda year, dest: dest / f"{year}.csv")
    assert cli.main(["fetch", "2025", "2026", "--out", str(tmp_path)]) == 0
    assert capsys.readouterr().out.count("wrote") == 2


def test_fetch_rejects_unknown_years(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        cli.main(["fetch", "1999"])


def test_load_without_a_database_explains(capsys: pytest.CaptureFixture[str]) -> None:
    url = "postgresql+psycopg://nobody:x@127.0.0.1:1/none?connect_timeout=2"
    assert cli.main(["load", str(FIXTURE), "--database-url", url]) == 1
    assert "is Postgres up? `make db`" in capsys.readouterr().err


def test_load_a_bad_file_exits_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "bad.csv"
    bad.write_text("a,b\n1,2\n", encoding="utf-8")
    assert cli.main(["load", str(bad)]) == 1
    assert "lacks required column(s)" in capsys.readouterr().err


@pytest.mark.postgres
def test_migrate_and_load(empty_db: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["migrate", "--database-url", empty_db]) == 0
    assert cli.main(["load", str(FIXTURE), "--database-url", empty_db]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "schema is at the latest migration"
    result = json.loads(lines[1])
    assert (result["file"], result["games"], result["player_rows"]) == ("oe_sample.csv", 24, 240)


@pytest.mark.postgres
def test_load_uses_the_environment_url(pg: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RIFT_DATABASE_URL", pg.url.render_as_string(hide_password=False))
    assert cli.main(["load", str(FIXTURE)]) == 0
    assert count(pg, "fact_game") == 48


@pytest.mark.postgres
def test_load_before_migrate_says_so(empty_db: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["load", str(FIXTURE), "--database-url", empty_db]) == 1
    assert "run `rift-analytics migrate` first" in capsys.readouterr().err


@pytest.mark.postgres
def test_a_copy_failure_is_a_clean_error(pg: Engine, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    # COPY runs on the raw psycopg connection, so its errors aren't SQLAlchemy's.
    path = tmp_path / "big.csv"
    pd.read_csv(FIXTURE, dtype=str).assign(kills="3000000000").to_csv(path, index=False)
    url = pg.url.render_as_string(hide_password=False)
    assert cli.main(["load", str(path), "--database-url", url]) == 1
    assert "out of range" in capsys.readouterr().err
    assert count(pg, "fact_game") == 0
