"""A synthetic dataset in the Oracle's Elixir layout, for tests and for working offline.

Everything here is made up: fictional leagues, teams and players (only the champion
names are real). The numbers are shaped like real games so the later sessions have
something to model: 12 rows per game, team rows equal to the sum of their players,
gold and XP at 10 and 15 minutes, and a winner that depends on the 15-minute gold lead.
About 1 game in 10 is "partial" (no timeline columns, some player ids missing), as in
the real files.
"""

from __future__ import annotations

import csv
import math
import random
from datetime import datetime, timedelta
from pathlib import Path

from rift_analytics.oracles_elixir import COLUMNS

POSITIONS = ("top", "jng", "mid", "bot", "sup")
CHAMPIONS = (
    "Aatrox", "Ahri", "Akali", "Alistar", "Ashe", "Azir", "Bard", "Braum", "Caitlyn",
    "Corki", "Ezreal", "Gnar", "Gragas", "Jarvan IV", "Jax", "Jayce", "Jhin", "Kai'Sa",
    "Kalista", "Karma", "K'Sante", "LeBlanc", "Lee Sin", "Leona", "Lucian", "Lulu",
    "Maokai", "Nautilus", "Nidalee", "Orianna", "Rakan", "Renekton", "Rell", "Rumble",
    "Sejuani", "Syndra", "Taliyah", "Varus", "Vi", "Viego", "Wukong", "Xayah", "Yone",
)  # fmt: skip
LEAGUES = ("FXL North", "FXL South", "FXL Cup")
TEAMS_PER_LEAGUE = 6
PATCHES = ("14.01", "14.02", "14.03", "14.04", "14.05", "14.06", "14.07", "14.08", "14.09", "14.10")
START = datetime(2024, 1, 15, 9, 0, 0)


def _sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def _split(total: int, weights: list[float], rng: random.Random) -> list[int]:
    """Split a whole number into len(weights) whole numbers that add up to it."""
    shares = [w * rng.uniform(0.6, 1.4) for w in weights]
    raw = [total * s / sum(shares) for s in shares]
    out = [int(r) for r in raw]
    for i in sorted(range(len(raw)), key=lambda i: raw[i] - out[i], reverse=True)[
        : total - sum(out)
    ]:
        out[i] += 1
    return out


def generate(games: int, seed: int = 13) -> list[dict[str, str]]:
    """Rows for `games` games, 12 per game, every value a string ('' when missing)."""
    rng = random.Random(seed)
    teams = [
        (league, f"FX {league.split()[-1]} {i:02d}", f"fx:team:{li:01d}{i:02d}", rng.gauss(0, 1))
        for li, league in enumerate(LEAGUES)
        for i in range(1, TEAMS_PER_LEAGUE + 1)
    ]
    roster = {team[2]: [f"fx:player:{team[2][-3:]}{p}" for p in range(5)] for team in teams}
    rows: list[dict[str, str]] = []
    for g in range(games):
        league = LEAGUES[g % len(LEAGUES)]
        blue, red = rng.sample([t for t in teams if t[0] == league], 2)
        patch_i = min(g * len(PATCHES) // max(games, 1), len(PATCHES) - 1)
        date = START + timedelta(
            days=patch_i * 14 + rng.randint(0, 13), minutes=rng.randint(0, 600)
        )
        partial = rng.random() < 0.1
        length = rng.randint(1500, 2400)
        diff15 = int(rng.gauss((blue[3] - red[3]) * 900 + 150, 2200))
        blue_wins = rng.random() < _sigmoid(diff15 / 1400 + 0.1)
        picks = rng.sample(CHAMPIONS, 20)
        game: dict[str, object] = {
            "gameid": f"FX-{seed}-{g:05d}",
            "datacompleteness": "partial" if partial else "complete",
            "url": "" if partial else f"https://example.invalid/match/{g}",
            "league": league,
            "year": str(date.year),
            "split": "Spring" if date.month < 6 else "Summer",
            "playoffs": "1" if g % 10 == 9 else "0",
            "date": date.strftime("%Y-%m-%d %H:%M:%S"),
            "game": str(1 + g % 3),
            "patch": PATCHES[patch_i],
            "gamelength": str(length),
        }
        gold15 = rng.randint(22000, 26000)
        sides = {
            "Blue": (blue, blue_wins, gold15 + diff15 // 2, picks[:5], picks[10:15]),
            "Red": (red, not blue_wins, gold15 - diff15 // 2, picks[5:10], picks[15:20]),
        }
        for side, (team, won, g15, champs, bans) in sides.items():
            rows.extend(_side_rows(rng, game, side, team, roster[team[2]], won, g15, champs, bans,
                                   length, partial))  # fmt: skip
        _fill_opponents(rows[-12:], partial)
    return rows


def _side_rows(
    rng: random.Random,
    game: dict[str, object],
    side: str,
    team: tuple[str, str, str, float],
    players: list[str],
    won: bool,
    gold15: int,
    champs: list[str],
    bans: list[str],
    length: int,
    partial: bool,
) -> list[dict[str, str]]:
    """Five player rows, then the team row (their sums)."""
    rows: list[dict[str, str]] = []
    minutes = length / 60
    kills = max(0, int(rng.gauss(17 if won else 9, 4)))
    deaths = max(0, int(rng.gauss(9 if won else 17, 4)))
    total_gold = int(gold15 * minutes / 15 * rng.uniform(0.95, 1.05)) + (4000 if won else 0)
    weights = [1.1, 0.9, 1.1, 1.2, 0.6]
    split = {
        "kills": _split(kills, weights, rng),
        "deaths": _split(deaths, [1, 1, 1, 1, 1], rng),
        "assists": _split(int(kills * 2.2), [0.8, 1.3, 1.0, 0.9, 1.6], rng),
        "totalgold": _split(total_gold, weights, rng),
        "damagetochampions": _split(int(minutes * rng.uniform(2200, 3200)), weights, rng),
        "visionscore": _split(int(minutes * rng.uniform(6, 9)), [0.6, 1.0, 0.7, 0.7, 2.0], rng),
        "total cs": _split(int(minutes * rng.uniform(30, 36)), [1.1, 0.8, 1.1, 1.2, 0.15], rng),
        "goldat10": _split(int(gold15 * 0.62), weights, rng),
        "xpat10": _split(int(gold15 * 0.7), [1.1, 0.9, 1.1, 1.0, 0.8], rng),
        "csat10": _split(rng.randint(300, 340), [1.1, 0.8, 1.1, 1.2, 0.1], rng),
        "goldat15": _split(gold15, weights, rng),
        "xpat15": _split(int(gold15 * 1.12), [1.1, 0.9, 1.1, 1.0, 0.8], rng),
        "csat15": _split(rng.randint(480, 540), [1.1, 0.8, 1.1, 1.2, 0.1], rng),
        "killsat15": _split(max(0, int(rng.gauss(3, 2))), weights, rng),
        "deathsat15": _split(max(0, int(rng.gauss(3, 2))), [1, 1, 1, 1, 1], rng),
    }
    timeline = {k for k in split if "at1" in k}
    base = dict.fromkeys(COLUMNS, "") | {k: str(v) for k, v in game.items()}
    base |= {"side": side, "teamname": team[1], "teamid": team[2], "result": "1" if won else "0"}
    for p, position in enumerate(POSITIONS):
        row = dict(base)
        pid = players[p]
        missing_id = partial and p == 4
        row |= {
            "participantid": str(p + 1 + (5 if side == "Red" else 0)),
            "position": position,
            "playername": f"fx_{pid[-4:]}",
            "playerid": "" if missing_id else pid,
            "champion": champs[p],
        }
        for col, values in split.items():
            if not (partial and col in timeline):
                row[col] = str(values[p])
        row["dpm"] = f"{split['damagetochampions'][p] / minutes:.4f}"
        row["cspm"] = f"{split['total cs'][p] / minutes:.4f}"
        rows.append(row)
    team_row = dict(base)
    team_row |= {
        "participantid": "100" if side == "Blue" else "200",
        "position": "team",
        "playername": "",
        "playerid": "",
        "champion": "",
        **{f"ban{i + 1}": b for i, b in enumerate(bans)},
        "teamkills": str(kills),
        "teamdeaths": str(deaths),
        "dragons": str(rng.randint(2, 4) if won else rng.randint(0, 2)),
        "elders": str(int(won and rng.random() < 0.15)),
        "heralds": str(rng.randint(0, 1)),
        "barons": str(rng.randint(1, 2) if won else rng.randint(0, 1)),
        "towers": str(rng.randint(7, 11) if won else rng.randint(0, 5)),
        "inhibitors": str(rng.randint(1, 3) if won else rng.randint(0, 1)),
        "turretplates": str(rng.randint(0, 8)),
        "firstblood": str(int(rng.random() < 0.5)),
        "firstdragon": str(int(rng.random() < 0.5)),
        "firstherald": str(int(rng.random() < 0.5)),
        "firstbaron": str(int(won and rng.random() < 0.8)),
        "firsttower": str(int(rng.random() < (0.6 if won else 0.4))),
        "team kpm": f"{kills / minutes:.4f}",
    }
    for col, values in split.items():
        if not (partial and col in timeline):
            team_row[col] = str(sum(values))
    team_row["dpm"] = f"{sum(split['damagetochampions']) / minutes:.4f}"
    team_row["cspm"] = f"{sum(split['total cs']) / minutes:.4f}"
    rows.append(team_row)
    return rows


def _fill_opponents(game_rows: list[dict[str, str]], partial: bool) -> None:
    """The opp_* and *diff* columns, which need both sides: team against team, and each
    player against the opposing player in the same position."""
    blue, red = game_rows[5], game_rows[11]
    for col in ("firstblood", "firstdragon", "firstherald", "firsttower"):
        red[col] = str(1 - int(blue[col]))  # exactly one team gets each first
    if blue["firstbaron"] == red["firstbaron"] == "1":
        (red if blue["result"] == "1" else blue)["firstbaron"] = "0"
    for me, them in ((blue, red), (red, blue)):
        for col in (
            "dragons",
            "elders",
            "heralds",
            "barons",
            "towers",
            "inhibitors",
            "turretplates",
        ):
            me[f"opp_{col}"] = them[col]
    if partial:
        return
    pairs = [(game_rows[i], game_rows[i + 6]) for i in range(6)]  # players by position, then teams
    for a, b in pairs:
        for me, them in ((a, b), (b, a)):
            for t in ("10", "15"):
                for stat in ("gold", "xp", "cs"):
                    me[f"opp_{stat}at{t}"] = them[f"{stat}at{t}"]
                    me[f"{stat}diffat{t}"] = str(
                        int(me[f"{stat}at{t}"]) - int(them[f"{stat}at{t}"])
                    )


def write_csv(path: Path, games: int, seed: int = 13) -> int:
    """Write the synthetic CSV and return the number of rows written."""
    rows = generate(games, seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)
