"""The star schema, as SQLAlchemy Core tables.

Dimensions have a surrogate integer key and a unique natural key from the source, so a
reload finds the same row instead of adding one. Facts are keyed by the source's own ids:

- fact_game: one row per team per game (grain: gameid + side). Both teams of a game are
  rows, so "blue side win rate" and "a team's games" are plain filters, not CASE
  expressions over blue_* and red_* columns.
- fact_player_game: one row per player per game (grain: gameid + participantid 1-10),
  tied to its team's fact_game row.

The facts' metric columns are listed once in FACT_GAME_METRICS and FACT_PLAYER_METRICS,
which the loader also uses to map source columns to table columns.
"""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    SmallInteger,
    Table,
    Text,
)

metadata = MetaData(
    naming_convention={
        "pk": "pk_%(table_name)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "ix": "ix_%(table_name)s_%(column_0_name)s",
    }
)

dim_league = Table(
    "dim_league",
    metadata,
    Column("league_key", Integer, primary_key=True),
    Column("league_name", Text, nullable=False, unique=True),
)

dim_patch = Table(
    "dim_patch",
    metadata,
    Column("patch_key", Integer, primary_key=True),
    Column("patch", Text, nullable=False, unique=True, comment="as published, e.g. '14.10'"),
    Column("major", SmallInteger, comment="14 in '14.10'; null if the patch isn't N.N"),
    Column("minor", SmallInteger, comment="10 in '14.10': sort by (major, minor), not text"),
)

dim_team = Table(
    "dim_team",
    metadata,
    Column("team_key", Integer, primary_key=True),
    Column(
        "team_id",
        Text,
        nullable=False,
        unique=True,
        comment="Oracle's Elixir teamid, or 'name:<teamname>' when it has none",
    ),
    Column("team_name", Text, nullable=False, comment="the name on the team's latest game"),
    Column("last_seen", DateTime, nullable=False, comment="date of the latest game loaded"),
)

dim_player = Table(
    "dim_player",
    metadata,
    Column("player_key", Integer, primary_key=True),
    Column(
        "player_id",
        Text,
        nullable=False,
        unique=True,
        comment="Oracle's Elixir playerid, or 'name:<playername>' when it has none",
    ),
    Column("player_name", Text, nullable=False, comment="the name on the player's latest game"),
    Column("last_seen", DateTime, nullable=False, comment="date of the latest game loaded"),
)

dim_champion = Table(
    "dim_champion",
    metadata,
    Column("champion_key", Integer, primary_key=True),
    Column("champion_name", Text, nullable=False, unique=True),
)

# (table column, source column, type). Bool columns are 0/1 in the source.
Metric = tuple[str, str, type[Integer] | type[Boolean] | type[Float[float]]]
_TIMELINE: list[Metric] = [
    (f"{stat}{kind}at{t}", f"{stat}{kind}at{t}", Integer)
    for t in ("10", "15")
    for stat, kind in (
        ("gold", ""),
        ("xp", ""),
        ("cs", ""),
        ("gold", "diff"),
        ("xp", "diff"),
        ("cs", "diff"),
        ("kills", ""),
        ("assists", ""),
        ("deaths", ""),
    )
]
FACT_GAME_METRICS: list[Metric] = [
    ("result", "result", Boolean),
    ("kills", "kills", Integer),
    ("deaths", "deaths", Integer),
    ("assists", "assists", Integer),
    ("team_kpm", "team kpm", Float),
    ("first_blood", "firstblood", Boolean),
    ("first_dragon", "firstdragon", Boolean),
    ("dragons", "dragons", Integer),
    ("opp_dragons", "opp_dragons", Integer),
    ("elders", "elders", Integer),
    ("opp_elders", "opp_elders", Integer),
    ("first_herald", "firstherald", Boolean),
    ("heralds", "heralds", Integer),
    ("opp_heralds", "opp_heralds", Integer),
    ("first_baron", "firstbaron", Boolean),
    ("barons", "barons", Integer),
    ("opp_barons", "opp_barons", Integer),
    ("first_tower", "firsttower", Boolean),
    ("towers", "towers", Integer),
    ("opp_towers", "opp_towers", Integer),
    ("first_mid_tower", "firstmidtower", Boolean),
    ("first_to_three_towers", "firsttothreetowers", Boolean),
    ("turret_plates", "turretplates", Integer),
    ("opp_turret_plates", "opp_turretplates", Integer),
    ("inhibitors", "inhibitors", Integer),
    ("opp_inhibitors", "opp_inhibitors", Integer),
    ("damage_to_champions", "damagetochampions", Integer),
    ("dpm", "dpm", Float),
    ("wards_placed", "wardsplaced", Integer),
    ("wards_killed", "wardskilled", Integer),
    ("vision_score", "visionscore", Integer),
    ("total_gold", "totalgold", Integer),
    ("earned_gold", "earnedgold", Integer),
    ("gold_spent", "goldspent", Integer),
    ("total_cs", "total cs", Integer),
    ("cspm", "cspm", Float),
    *_TIMELINE,
]
FACT_PLAYER_METRICS: list[Metric] = [
    ("result", "result", Boolean),
    ("kills", "kills", Integer),
    ("deaths", "deaths", Integer),
    ("assists", "assists", Integer),
    ("double_kills", "doublekills", Integer),
    ("triple_kills", "triplekills", Integer),
    ("quadra_kills", "quadrakills", Integer),
    ("penta_kills", "pentakills", Integer),
    ("first_blood_kill", "firstbloodkill", Boolean),
    ("damage_to_champions", "damagetochampions", Integer),
    ("dpm", "dpm", Float),
    ("damage_share", "damageshare", Float),
    ("damage_taken_per_minute", "damagetakenperminute", Float),
    ("wards_placed", "wardsplaced", Integer),
    ("wards_killed", "wardskilled", Integer),
    ("control_wards_bought", "controlwardsbought", Integer),
    ("vision_score", "visionscore", Integer),
    ("vspm", "vspm", Float),
    ("total_gold", "totalgold", Integer),
    ("earned_gold", "earnedgold", Integer),
    ("earned_gold_share", "earnedgoldshare", Float),
    ("total_cs", "total cs", Integer),
    ("cspm", "cspm", Float),
    *_TIMELINE,
]


def _champion_fk(name: str) -> Column[int]:
    return Column(name, Integer, ForeignKey("dim_champion.champion_key"))


fact_game = Table(
    "fact_game",
    metadata,
    Column("gameid", Text, primary_key=True),
    Column("side", Text, primary_key=True),
    Column("team_key", Integer, ForeignKey("dim_team.team_key"), nullable=False),
    Column("opponent_team_key", Integer, ForeignKey("dim_team.team_key"), nullable=False),
    Column("league_key", Integer, ForeignKey("dim_league.league_key"), nullable=False),
    Column("patch_key", Integer, ForeignKey("dim_patch.patch_key")),
    Column("game_date", DateTime, nullable=False),
    Column("year", SmallInteger),
    Column("split", Text),
    Column("playoffs", Boolean),
    Column(
        "game_in_series", SmallInteger, comment="Oracle's Elixir 'game': 1 for game 1 of a series"
    ),
    Column(
        "data_completeness", Text, nullable=False, comment="'complete' or 'partial' (no timeline)"
    ),
    Column("url", Text),
    Column("game_length_s", Integer),
    *[Column(name, type_) for name, _, type_ in FACT_GAME_METRICS],
    *[_champion_fk(f"ban{i}_champion_key") for i in range(1, 6)],
    CheckConstraint("side in ('Blue', 'Red')", name="side"),
    CheckConstraint("team_key <> opponent_team_key", name="two_teams"),
    Index(None, "team_key"),
    Index(None, "league_key", "patch_key"),
    Index(None, "game_date"),
)

fact_player_game = Table(
    "fact_player_game",
    metadata,
    Column("gameid", Text, primary_key=True),
    Column("participantid", SmallInteger, primary_key=True),
    Column("side", Text, nullable=False),
    Column("position", Text, nullable=False),
    Column(
        "player_key",
        Integer,
        ForeignKey("dim_player.player_key"),
        comment="null when the source names no player",
    ),
    Column("team_key", Integer, ForeignKey("dim_team.team_key"), nullable=False),
    Column("champion_key", Integer, ForeignKey("dim_champion.champion_key"), nullable=False),
    *[Column(name, type_) for name, _, type_ in FACT_PLAYER_METRICS],
    ForeignKeyConstraint(
        ["gameid", "side"], ["fact_game.gameid", "fact_game.side"], ondelete="CASCADE"
    ),
    CheckConstraint("participantid between 1 and 10", name="participant"),
    CheckConstraint("position in ('top', 'jng', 'mid', 'bot', 'sup')", name="position"),
    Index(None, "player_key"),
    Index(None, "champion_key"),
)
