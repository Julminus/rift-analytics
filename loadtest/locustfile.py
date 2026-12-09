"""Load test of the GraphQL API: a mix of the queries a stats site would send.

Run from the compose network (`make loadtest`), so Docker Desktop's port forwarding
isn't part of the measurement. A request counts as failed if the response has GraphQL
errors, not only on a bad HTTP status.
"""

from __future__ import annotations

import random
from typing import Any

from locust import HttpUser, between, task

GAMES = """{ games(first: 20) { nodes { id date league patch winner { name }
  blue { team { name } goldDiffAt15 players { champion { name } player { name } } }
  red { team { name } players { champion { name } } } } } }"""
SIDE = "bans { name } players { position champion { name } kills deaths assists }"
GAME = f"""query($id: ID!) {{ game(id: $id) {{ date league winner {{ name }}
  blue {{ team {{ name record {{ wins games }} }} {SIDE} }}
  red {{ team {{ name }} {SIDE} }} }} }}"""
META = """query($patch: String!) { championMeta(patch: $patch, first: 10) {
  nodes { champion { name } presence pickRate banRate winRate } } }"""
PREDICT = """query($gold: Float!, $kills: Float!) { predictWinProbability(input: {side: BLUE,
  goldDiff15: $gold, xpDiff15: 0, csDiff15: 0, killDiff15: $kills}) { probability } }"""
TEAMS = "{ teams(first: 20) { nodes { name record { games wins winRate } } } }"


class StatsSiteUser(HttpUser):
    wait_time = between(0.5, 1.5)

    def on_start(self) -> None:
        ids = self.graphql("setup: game ids", "{ games(first: 100) { nodes { id } } }")
        self.game_ids = [g["id"] for g in ids["games"]["nodes"]] if ids else []
        patches = self.graphql("setup: patches", "{ patches { patch } }")
        self.patches = [p["patch"] for p in patches["patches"]] if patches else []

    def graphql(self, name: str, query: str, **variables: Any) -> dict[str, Any] | None:
        payload = {"query": query, "variables": variables}
        with self.client.post("/graphql", json=payload, name=name, catch_response=True) as r:
            body = r.json() if r.ok else {}
            if not r.ok or body.get("errors"):
                r.failure(str(body.get("errors") or r.status_code)[:200])
                return None
            return body["data"]  # type: ignore[no-any-return]

    @task(4)
    def latest_games(self) -> None:
        self.graphql("games page (20, nested)", GAMES)

    @task(2)
    def one_game(self) -> None:
        if self.game_ids:
            self.graphql("game detail", GAME, id=random.choice(self.game_ids))

    @task(2)
    def champion_meta(self) -> None:
        if self.patches:
            self.graphql("championMeta", META, patch=random.choice(self.patches))

    @task(1)
    def predict(self) -> None:
        gold, kills = random.uniform(-5000, 5000), random.randint(-5, 5)
        self.graphql("predictWinProbability", PREDICT, gold=gold, kills=kills)

    @task(1)
    def teams(self) -> None:
        self.graphql("teams with records", TEAMS)
