from __future__ import annotations

import http.client
import io
from pathlib import Path
from typing import Any

import pytest

from rift_analytics import oracles_elixir as oe

GOOD = b"gameid,datacompleteness,url\nA,complete,\n"
QUOTA = b"<!DOCTYPE html><html><head><title>Google Drive - Quota exceeded</title>..."


class FakeResponse(io.BytesIO):
    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def serve(monkeypatch: pytest.MonkeyPatch, body: bytes | Exception) -> list[Any]:
    calls: list[Any] = []

    def urlopen(request: Any, timeout: float) -> FakeResponse:
        calls.append(request)
        if isinstance(body, Exception):
            raise body
        return FakeResponse(body)

    monkeypatch.setattr(oe.urllib.request, "urlopen", urlopen)
    return calls


def test_downloads_the_year(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls = serve(monkeypatch, GOOD)
    path = oe.fetch_year(2026, tmp_path / "raw")
    assert path == tmp_path / "raw" / "2026_LoL_esports_match_data_from_OraclesElixir.csv"
    assert path.read_bytes() == GOOD
    assert oe.DRIVE_IDS[2026] in calls[0].full_url
    assert list(path.parent.iterdir()) == [path]


def test_quota_page_is_an_error_and_leaves_no_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    serve(monkeypatch, QUOTA)
    with pytest.raises(oe.FetchError, match=r"quota for this file is used up.*by hand"):
        oe.fetch_year(2025, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_other_html_is_an_error_without_the_quota_hint(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    serve(monkeypatch, b"<html>sign in</html>")
    with pytest.raises(oe.FetchError) as err:
        oe.fetch_year(2025, tmp_path)
    assert "quota" not in str(err.value)
    assert list(tmp_path.iterdir()) == []


def test_network_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    serve(monkeypatch, TimeoutError("timed out"))
    with pytest.raises(oe.FetchError, match="downloading the 2024 CSV failed: timed out"):
        oe.fetch_year(2024, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_unknown_year(tmp_path: Path) -> None:
    with pytest.raises(oe.FetchError, match="no Oracle's Elixir file id for 2013"):
        oe.fetch_year(2013, tmp_path)


def test_columns_are_the_2024_header() -> None:
    assert len(oe.COLUMNS) == len(set(oe.COLUMNS)) == 123
    assert oe.COLUMNS[:5] == ("gameid", "datacompleteness", "url", "league", "year")
    assert oe.COLUMNS[-1] == "opp_deathsat15"


def test_a_cut_download_leaves_no_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    class Cut(FakeResponse):
        def read(self, n: int | None = -1) -> bytes:
            if self.tell() > 0:
                raise http.client.IncompleteRead(b"partial")
            return super().read(n)

    monkeypatch.setattr(oe.urllib.request, "urlopen", lambda request, timeout: Cut(GOOD))
    with pytest.raises(oe.FetchError, match="downloading the 2026 CSV failed"):
        oe.fetch_year(2026, tmp_path)
    assert list(tmp_path.iterdir()) == []
