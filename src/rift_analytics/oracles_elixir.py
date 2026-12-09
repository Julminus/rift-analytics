"""Oracle's Elixir match-data CSVs: the column layout and the yearly download.

Oracle's Elixir (https://oracleselixir.com, by Tim Sevenhuysen) publishes one CSV per
year of professional League of Legends games. Each game has 12 rows: one per player
(participantid 1-10, position top/jng/mid/bot/sup) and one per team (participantid
100 for blue, 200 for red, position "team"). The files live in a public Google Drive
folder; this module downloads one by its file id.
"""

from __future__ import annotations

import http.client
import shutil
import urllib.request
from pathlib import Path

# The header of the 2024 file, in order (123 columns). Since 2024 the files stop at 15
# minutes: the at20/at25 columns of earlier years are gone.
COLUMNS: tuple[str, ...] = (
    "gameid", "datacompleteness", "url", "league", "year", "split", "playoffs", "date",
    "game", "patch", "participantid", "side", "position", "playername", "playerid",
    "teamname", "teamid", "champion", "ban1", "ban2", "ban3", "ban4", "ban5", "gamelength",
    "result", "kills", "deaths", "assists", "teamkills", "teamdeaths", "doublekills",
    "triplekills", "quadrakills", "pentakills", "firstblood", "firstbloodkill",
    "firstbloodassist", "firstbloodvictim", "team kpm", "ckpm", "firstdragon", "dragons",
    "opp_dragons", "elementaldrakes", "opp_elementaldrakes", "infernals", "mountains",
    "clouds", "oceans", "chemtechs", "hextechs", "dragons (type unknown)", "elders",
    "opp_elders", "firstherald", "heralds", "opp_heralds", "firstbaron", "barons",
    "opp_barons", "firsttower", "towers", "opp_towers", "firstmidtower",
    "firsttothreetowers", "turretplates", "opp_turretplates", "inhibitors",
    "opp_inhibitors", "damagetochampions", "dpm", "damageshare", "damagetakenperminute",
    "damagemitigatedperminute", "wardsplaced", "wpm", "wardskilled", "wcpm",
    "controlwardsbought", "visionscore", "vspm", "totalgold", "earnedgold", "earned gpm",
    "earnedgoldshare", "goldspent", "gspd", "total cs", "minionkills", "monsterkills",
    "monsterkillsownjungle", "monsterkillsenemyjungle", "cspm",
    "goldat10", "xpat10", "csat10", "opp_goldat10", "opp_xpat10", "opp_csat10",
    "golddiffat10", "xpdiffat10", "csdiffat10", "killsat10", "assistsat10", "deathsat10",
    "opp_killsat10", "opp_assistsat10", "opp_deathsat10",
    "goldat15", "xpat15", "csat15", "opp_goldat15", "opp_xpat15", "opp_csat15",
    "golddiffat15", "xpdiffat15", "csdiffat15", "killsat15", "assistsat15", "deathsat15",
    "opp_killsat15", "opp_assistsat15", "opp_deathsat15",
)  # fmt: skip

# Google Drive file ids in the public Oracle's Elixir folder
# (https://drive.google.com/drive/folders/1gLSw0RLjBbtaNy0dgnGQDAZOHIgCe-HH), read 2026-12-09.
DRIVE_IDS: dict[int, str] = {
    2014: "12syQsRH2QnKrQZTQQ6G5zyVeTG2pAYvu",
    2015: "1qyckLuw0-hJM8XqFhlV9l1xAbr3H78T_",
    2016: "1muyfpaIqk8_0BFkgLCWXDGNgWSXoPBwG",
    2017: "11fx3nNjSYB0X8vKxLAbYOrS2Bu6avm9A",
    2018: "1GsNetJQOMx0QJ6_FN8M1kwGvU_GPPcPZ",
    2019: "11eKtScnZcpfZcD3w3UrD7nnpfLHvj9_t",
    2020: "1dlSIczXShnv1vIfGNvBjgk-thMKA5j7d",
    2021: "1fzwTTz77hcnYjOnO9ONeoPrkWCoOSecA",
    2022: "1EHmptHyzY8owv0BAcNKtkQpMwfkURwRy",
    2023: "1XXk2LO0CsNADBB1LRGOV5rUpyZdEZ8s2",
    2024: "1IjIEhLc9n8eLKeY-yh_YigKVWbhgGBsN",
    2025: "1v6LRphp2kYciU4SXp0PCjEMuev1bDejc",
    2026: "1hnpbrUpBMS1TZI7IovfpKeZfWJH1Aptm",
}
DOWNLOAD_URL = "https://drive.usercontent.google.com/download?id={id}&export=download&confirm=t"
DOWNLOADS_PAGE = "https://oracleselixir.com/tools/downloads"
TIMEOUT_S = 120


class FetchError(RuntimeError):
    """The yearly CSV could not be downloaded."""


def file_name(year: int) -> str:
    return f"{year}_LoL_esports_match_data_from_OraclesElixir.csv"


def fetch_year(year: int, dest_dir: Path) -> Path:
    """Download one year's CSV into dest_dir and return its path.

    The file is written to a .part file first and renamed only once its first line is
    the expected header, so a quota page or a cut connection never leaves a CSV behind.
    """
    if year not in DRIVE_IDS:
        known = f"{min(DRIVE_IDS)}-{max(DRIVE_IDS)}"
        raise FetchError(f"no Oracle's Elixir file id for {year} (known: {known})")
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / file_name(year)
    part = target.with_suffix(".csv.part")
    request = urllib.request.Request(
        DOWNLOAD_URL.format(id=DRIVE_IDS[year]), headers={"User-Agent": "rift-analytics"}
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response, part.open("wb") as f:
            head = response.read(len(COLUMNS[0]) + 1)
            if not head.startswith(b"gameid,"):
                quota = b"quota" in (head + response.read(4096)).lower()
                raise FetchError(
                    f"Google Drive did not return the {year} CSV"
                    + (
                        " (its download quota for this file is used up; try again later)"
                        if quota
                        else ""
                    )
                    + f". Download it by hand from {DOWNLOADS_PAGE} into {dest_dir}."
                )
            f.write(head)
            shutil.copyfileobj(response, f)
    except (OSError, http.client.HTTPException) as exc:  # IncompleteRead is the latter
        part.unlink(missing_ok=True)
        raise FetchError(f"downloading the {year} CSV failed: {exc}") from exc
    except FetchError:
        part.unlink(missing_ok=True)
        raise
    part.replace(target)
    return target
