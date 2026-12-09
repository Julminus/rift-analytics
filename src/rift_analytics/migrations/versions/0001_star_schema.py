"""star schema

Revision ID: 0001
Revises:
Create Date: 2026-12-09 21:59:43.675299
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "dim_champion",
        sa.Column("champion_key", sa.Integer(), nullable=False),
        sa.Column("champion_name", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("champion_key", name=op.f("pk_dim_champion")),
        sa.UniqueConstraint("champion_name", name=op.f("uq_dim_champion_champion_name")),
    )
    op.create_table(
        "dim_league",
        sa.Column("league_key", sa.Integer(), nullable=False),
        sa.Column("league_name", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("league_key", name=op.f("pk_dim_league")),
        sa.UniqueConstraint("league_name", name=op.f("uq_dim_league_league_name")),
    )
    op.create_table(
        "dim_patch",
        sa.Column("patch_key", sa.Integer(), nullable=False),
        sa.Column("patch", sa.Text(), nullable=False, comment="as published, e.g. '14.10'"),
        sa.Column(
            "major",
            sa.SmallInteger(),
            nullable=True,
            comment="14 in '14.10'; null if the patch isn't N.N",
        ),
        sa.Column(
            "minor",
            sa.SmallInteger(),
            nullable=True,
            comment="10 in '14.10': sort by (major, minor), not text",
        ),
        sa.PrimaryKeyConstraint("patch_key", name=op.f("pk_dim_patch")),
        sa.UniqueConstraint("patch", name=op.f("uq_dim_patch_patch")),
    )
    op.create_table(
        "dim_player",
        sa.Column("player_key", sa.Integer(), nullable=False),
        sa.Column(
            "player_id",
            sa.Text(),
            nullable=False,
            comment="Oracle's Elixir playerid, or 'name:<playername>' when it has none",
        ),
        sa.Column(
            "player_name", sa.Text(), nullable=False, comment="the name on the player's latest game"
        ),
        sa.Column(
            "last_seen", sa.DateTime(), nullable=False, comment="date of the latest game loaded"
        ),
        sa.PrimaryKeyConstraint("player_key", name=op.f("pk_dim_player")),
        sa.UniqueConstraint("player_id", name=op.f("uq_dim_player_player_id")),
    )
    op.create_table(
        "dim_team",
        sa.Column("team_key", sa.Integer(), nullable=False),
        sa.Column(
            "team_id",
            sa.Text(),
            nullable=False,
            comment="Oracle's Elixir teamid, or 'name:<teamname>' when it has none",
        ),
        sa.Column(
            "team_name", sa.Text(), nullable=False, comment="the name on the team's latest game"
        ),
        sa.Column(
            "last_seen", sa.DateTime(), nullable=False, comment="date of the latest game loaded"
        ),
        sa.PrimaryKeyConstraint("team_key", name=op.f("pk_dim_team")),
        sa.UniqueConstraint("team_id", name=op.f("uq_dim_team_team_id")),
    )
    op.create_table(
        "fact_game",
        sa.Column("gameid", sa.Text(), nullable=False),
        sa.Column("side", sa.Text(), nullable=False),
        sa.Column("team_key", sa.Integer(), nullable=False),
        sa.Column("opponent_team_key", sa.Integer(), nullable=False),
        sa.Column("league_key", sa.Integer(), nullable=False),
        sa.Column("patch_key", sa.Integer(), nullable=True),
        sa.Column("game_date", sa.DateTime(), nullable=False),
        sa.Column("year", sa.SmallInteger(), nullable=True),
        sa.Column("split", sa.Text(), nullable=True),
        sa.Column("playoffs", sa.Boolean(), nullable=True),
        sa.Column(
            "game_in_series",
            sa.SmallInteger(),
            nullable=True,
            comment="Oracle's Elixir 'game': 1 for game 1 of a series",
        ),
        sa.Column(
            "data_completeness",
            sa.Text(),
            nullable=False,
            comment="'complete' or 'partial' (no timeline)",
        ),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("game_length_s", sa.Integer(), nullable=True),
        sa.Column("result", sa.Boolean(), nullable=True),
        sa.Column("kills", sa.Integer(), nullable=True),
        sa.Column("deaths", sa.Integer(), nullable=True),
        sa.Column("assists", sa.Integer(), nullable=True),
        sa.Column("team_kpm", sa.Float(), nullable=True),
        sa.Column("first_blood", sa.Boolean(), nullable=True),
        sa.Column("first_dragon", sa.Boolean(), nullable=True),
        sa.Column("dragons", sa.Integer(), nullable=True),
        sa.Column("opp_dragons", sa.Integer(), nullable=True),
        sa.Column("elders", sa.Integer(), nullable=True),
        sa.Column("opp_elders", sa.Integer(), nullable=True),
        sa.Column("first_herald", sa.Boolean(), nullable=True),
        sa.Column("heralds", sa.Integer(), nullable=True),
        sa.Column("opp_heralds", sa.Integer(), nullable=True),
        sa.Column("first_baron", sa.Boolean(), nullable=True),
        sa.Column("barons", sa.Integer(), nullable=True),
        sa.Column("opp_barons", sa.Integer(), nullable=True),
        sa.Column("first_tower", sa.Boolean(), nullable=True),
        sa.Column("towers", sa.Integer(), nullable=True),
        sa.Column("opp_towers", sa.Integer(), nullable=True),
        sa.Column("first_mid_tower", sa.Boolean(), nullable=True),
        sa.Column("first_to_three_towers", sa.Boolean(), nullable=True),
        sa.Column("turret_plates", sa.Integer(), nullable=True),
        sa.Column("opp_turret_plates", sa.Integer(), nullable=True),
        sa.Column("inhibitors", sa.Integer(), nullable=True),
        sa.Column("opp_inhibitors", sa.Integer(), nullable=True),
        sa.Column("damage_to_champions", sa.Integer(), nullable=True),
        sa.Column("dpm", sa.Float(), nullable=True),
        sa.Column("wards_placed", sa.Integer(), nullable=True),
        sa.Column("wards_killed", sa.Integer(), nullable=True),
        sa.Column("vision_score", sa.Integer(), nullable=True),
        sa.Column("total_gold", sa.Integer(), nullable=True),
        sa.Column("earned_gold", sa.Integer(), nullable=True),
        sa.Column("gold_spent", sa.Integer(), nullable=True),
        sa.Column("total_cs", sa.Integer(), nullable=True),
        sa.Column("cspm", sa.Float(), nullable=True),
        sa.Column("goldat10", sa.Integer(), nullable=True),
        sa.Column("xpat10", sa.Integer(), nullable=True),
        sa.Column("csat10", sa.Integer(), nullable=True),
        sa.Column("golddiffat10", sa.Integer(), nullable=True),
        sa.Column("xpdiffat10", sa.Integer(), nullable=True),
        sa.Column("csdiffat10", sa.Integer(), nullable=True),
        sa.Column("killsat10", sa.Integer(), nullable=True),
        sa.Column("assistsat10", sa.Integer(), nullable=True),
        sa.Column("deathsat10", sa.Integer(), nullable=True),
        sa.Column("goldat15", sa.Integer(), nullable=True),
        sa.Column("xpat15", sa.Integer(), nullable=True),
        sa.Column("csat15", sa.Integer(), nullable=True),
        sa.Column("golddiffat15", sa.Integer(), nullable=True),
        sa.Column("xpdiffat15", sa.Integer(), nullable=True),
        sa.Column("csdiffat15", sa.Integer(), nullable=True),
        sa.Column("killsat15", sa.Integer(), nullable=True),
        sa.Column("assistsat15", sa.Integer(), nullable=True),
        sa.Column("deathsat15", sa.Integer(), nullable=True),
        sa.Column("ban1_champion_key", sa.Integer(), nullable=True),
        sa.Column("ban2_champion_key", sa.Integer(), nullable=True),
        sa.Column("ban3_champion_key", sa.Integer(), nullable=True),
        sa.Column("ban4_champion_key", sa.Integer(), nullable=True),
        sa.Column("ban5_champion_key", sa.Integer(), nullable=True),
        sa.CheckConstraint("side in ('Blue', 'Red')", name=op.f("ck_fact_game_side")),
        sa.CheckConstraint("team_key <> opponent_team_key", name=op.f("ck_fact_game_two_teams")),
        sa.ForeignKeyConstraint(
            ["ban1_champion_key"],
            ["dim_champion.champion_key"],
            name=op.f("fk_fact_game_ban1_champion_key_dim_champion"),
        ),
        sa.ForeignKeyConstraint(
            ["ban2_champion_key"],
            ["dim_champion.champion_key"],
            name=op.f("fk_fact_game_ban2_champion_key_dim_champion"),
        ),
        sa.ForeignKeyConstraint(
            ["ban3_champion_key"],
            ["dim_champion.champion_key"],
            name=op.f("fk_fact_game_ban3_champion_key_dim_champion"),
        ),
        sa.ForeignKeyConstraint(
            ["ban4_champion_key"],
            ["dim_champion.champion_key"],
            name=op.f("fk_fact_game_ban4_champion_key_dim_champion"),
        ),
        sa.ForeignKeyConstraint(
            ["ban5_champion_key"],
            ["dim_champion.champion_key"],
            name=op.f("fk_fact_game_ban5_champion_key_dim_champion"),
        ),
        sa.ForeignKeyConstraint(
            ["league_key"],
            ["dim_league.league_key"],
            name=op.f("fk_fact_game_league_key_dim_league"),
        ),
        sa.ForeignKeyConstraint(
            ["opponent_team_key"],
            ["dim_team.team_key"],
            name=op.f("fk_fact_game_opponent_team_key_dim_team"),
        ),
        sa.ForeignKeyConstraint(
            ["patch_key"], ["dim_patch.patch_key"], name=op.f("fk_fact_game_patch_key_dim_patch")
        ),
        sa.ForeignKeyConstraint(
            ["team_key"], ["dim_team.team_key"], name=op.f("fk_fact_game_team_key_dim_team")
        ),
        sa.PrimaryKeyConstraint("gameid", "side", name=op.f("pk_fact_game")),
    )
    op.create_index(op.f("ix_fact_game_game_date"), "fact_game", ["game_date"], unique=False)
    op.create_index(
        op.f("ix_fact_game_league_key"), "fact_game", ["league_key", "patch_key"], unique=False
    )
    op.create_index(op.f("ix_fact_game_team_key"), "fact_game", ["team_key"], unique=False)
    op.create_table(
        "fact_player_game",
        sa.Column("gameid", sa.Text(), nullable=False),
        sa.Column("participantid", sa.SmallInteger(), nullable=False),
        sa.Column("side", sa.Text(), nullable=False),
        sa.Column("position", sa.Text(), nullable=False),
        sa.Column(
            "player_key",
            sa.Integer(),
            nullable=True,
            comment="null when the source names no player",
        ),
        sa.Column("team_key", sa.Integer(), nullable=False),
        sa.Column("champion_key", sa.Integer(), nullable=False),
        sa.Column("result", sa.Boolean(), nullable=True),
        sa.Column("kills", sa.Integer(), nullable=True),
        sa.Column("deaths", sa.Integer(), nullable=True),
        sa.Column("assists", sa.Integer(), nullable=True),
        sa.Column("double_kills", sa.Integer(), nullable=True),
        sa.Column("triple_kills", sa.Integer(), nullable=True),
        sa.Column("quadra_kills", sa.Integer(), nullable=True),
        sa.Column("penta_kills", sa.Integer(), nullable=True),
        sa.Column("first_blood_kill", sa.Boolean(), nullable=True),
        sa.Column("damage_to_champions", sa.Integer(), nullable=True),
        sa.Column("dpm", sa.Float(), nullable=True),
        sa.Column("damage_share", sa.Float(), nullable=True),
        sa.Column("damage_taken_per_minute", sa.Float(), nullable=True),
        sa.Column("wards_placed", sa.Integer(), nullable=True),
        sa.Column("wards_killed", sa.Integer(), nullable=True),
        sa.Column("control_wards_bought", sa.Integer(), nullable=True),
        sa.Column("vision_score", sa.Integer(), nullable=True),
        sa.Column("vspm", sa.Float(), nullable=True),
        sa.Column("total_gold", sa.Integer(), nullable=True),
        sa.Column("earned_gold", sa.Integer(), nullable=True),
        sa.Column("earned_gold_share", sa.Float(), nullable=True),
        sa.Column("total_cs", sa.Integer(), nullable=True),
        sa.Column("cspm", sa.Float(), nullable=True),
        sa.Column("goldat10", sa.Integer(), nullable=True),
        sa.Column("xpat10", sa.Integer(), nullable=True),
        sa.Column("csat10", sa.Integer(), nullable=True),
        sa.Column("golddiffat10", sa.Integer(), nullable=True),
        sa.Column("xpdiffat10", sa.Integer(), nullable=True),
        sa.Column("csdiffat10", sa.Integer(), nullable=True),
        sa.Column("killsat10", sa.Integer(), nullable=True),
        sa.Column("assistsat10", sa.Integer(), nullable=True),
        sa.Column("deathsat10", sa.Integer(), nullable=True),
        sa.Column("goldat15", sa.Integer(), nullable=True),
        sa.Column("xpat15", sa.Integer(), nullable=True),
        sa.Column("csat15", sa.Integer(), nullable=True),
        sa.Column("golddiffat15", sa.Integer(), nullable=True),
        sa.Column("xpdiffat15", sa.Integer(), nullable=True),
        sa.Column("csdiffat15", sa.Integer(), nullable=True),
        sa.Column("killsat15", sa.Integer(), nullable=True),
        sa.Column("assistsat15", sa.Integer(), nullable=True),
        sa.Column("deathsat15", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "position in ('top', 'jng', 'mid', 'bot', 'sup')",
            name=op.f("ck_fact_player_game_position"),
        ),
        sa.CheckConstraint(
            "participantid between 1 and 10", name=op.f("ck_fact_player_game_participant")
        ),
        sa.ForeignKeyConstraint(
            ["champion_key"],
            ["dim_champion.champion_key"],
            name=op.f("fk_fact_player_game_champion_key_dim_champion"),
        ),
        sa.ForeignKeyConstraint(
            ["gameid", "side"],
            ["fact_game.gameid", "fact_game.side"],
            name=op.f("fk_fact_player_game_gameid_fact_game"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["player_key"],
            ["dim_player.player_key"],
            name=op.f("fk_fact_player_game_player_key_dim_player"),
        ),
        sa.ForeignKeyConstraint(
            ["team_key"], ["dim_team.team_key"], name=op.f("fk_fact_player_game_team_key_dim_team")
        ),
        sa.PrimaryKeyConstraint("gameid", "participantid", name=op.f("pk_fact_player_game")),
    )
    op.create_index(
        op.f("ix_fact_player_game_champion_key"), "fact_player_game", ["champion_key"], unique=False
    )
    op.create_index(
        op.f("ix_fact_player_game_player_key"), "fact_player_game", ["player_key"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_fact_player_game_player_key"), table_name="fact_player_game")
    op.drop_index(op.f("ix_fact_player_game_champion_key"), table_name="fact_player_game")
    op.drop_table("fact_player_game")
    op.drop_index(op.f("ix_fact_game_team_key"), table_name="fact_game")
    op.drop_index(op.f("ix_fact_game_league_key"), table_name="fact_game")
    op.drop_index(op.f("ix_fact_game_game_date"), table_name="fact_game")
    op.drop_table("fact_game")
    op.drop_table("dim_team")
    op.drop_table("dim_player")
    op.drop_table("dim_patch")
    op.drop_table("dim_league")
    op.drop_table("dim_champion")
