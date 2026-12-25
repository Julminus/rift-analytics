# Every measurement

Moved from the [README](../README.md#results), which has the short version.

All measured on one Windows 11 PC (Postgres 17.7 in Docker Desktop). The real-data rows
come from Oracle's Elixir's 2026 file (downloaded 11 December 2026); the synthetic rows from
[`docs/results/load-s13.json`](results/load-s13.json) and the `locust-s17` CSVs
([`docs/results/README.md`](results/README.md) says which file holds which number).

| What | Number |
|---|---|
| **Real:** the 2026 file, 9,966 games, 119,592 CSV rows, 80 MB | loaded in **8.65 s** (one run, from the host); 0 games and 0 rows dropped, every game with 10 players; 167 games are "partial" (no timeline) and 13 more have empty 15-minute values |
| **Real:** the win-probability model on the 2,312 games of the newest patches (16.16 to 16.23), never seen in training | logistic regression **log loss 0.503, Brier 0.168, ROC AUC 0.830**, against 0.690 / 0.249 / 0.5 for always predicting the base rate; LightGBM 0.508 / 0.170 / 0.826 ([`model-s18.json`](results/model-s18.json)); retrained inside the stack's container, the same four decimals |
| **Real:** the team-strength model (the same logistic regression plus each team's Elo rating before the game), on the 2,085 of those games where both teams had played 10+ games | **log loss 0.4964, Brier 0.1659, ROC AUC 0.8352**, against 0.5095 / 0.1711 / 0.8244 without Elo on the same games ([`model-s18.json`](results/model-s18.json), `team_strength`); the API uses it when a prediction names both teams |
| **Real:** the drift check (`rift-analytics drift`), the shipped model against its held-out patches and months | **no alert** on any of the 9 windows with 100+ games (4 patches, 4 months, all 2,312 games); alerts on random 300-game batches of those games: as drawn **7.0%** (14 of 200; pre-registered "at most 5%", missed); gold differences ×1.5 **75.5%** ("at least 80%", missed), ×2 100%; 10% of results flipped 92.5% ([`drift-s18f.json`](results/drift-s18f.json)) |
| **Real:** the drift check's v2 rule (v1's thresholds, judged on 400+ games), chosen on 2026 by a pre-registered 16-rule grid before any 2025 game was on this machine | random 400-game batches, search patches 16.16–16.17 / held-out 16.18–16.23: false alarms **2.5% / 1.0%** (target at most 5%), gold ×1.5 caught **85.5% / 97.0%** (target at least 80%) ([`drift-s18h.json`](results/drift-s18h.json)) |
| **Real:** the 2026 model on the season before its own (2025, 9,224 games), by a test written down before the data arrived | **Not shown to break**: no drift alarm on the season or on any of its 10 full months; log loss 0.516 / ROC AUC 0.820, within noise of 2026's held-out 0.503 / 0.830; post hoc, its probabilities look slightly too cautious ([`drift-2025/`](results/drift-2025/README.md)) |
| **Real:** load test, API in Docker (4 workers), 100 Locust users, 60 s | **95.8 req/s, p50 33 ms, p95 140 ms**, 0 failures in 5,722 requests ([`locust-s18-real-100users-4workers_stats.csv`](results/locust-s18-real-100users-4workers_stats.csv)); the slowest query is a patch's champion meta, p50 98 ms |
| **Real:** do LEC games swing more? Noticed in 2026, then tested on 2025 (9,224 games) by a test written down first | **Replicates**, as registered: the team 2k down at 15 won **20.8%** of LEC games with a 2k+ lead (20 of 96) against 11.7% elsewhere (p = 0.0085); LEC's gold-lead slope 0.463 against 0.629 (p = 0.0073), but its team-pair cluster interval reaches 0 ([`lec-s18n/`](results/lec-s18n/README.md)) |
| Tests | 239, against a real Postgres 17 (no SQLite stand-in), 99% branch coverage |

All 8 pre-registered tests on one page (the 2027 one not yet run), missed expectations included, with the commits that show which registrations provably came first: [`docs/preregistrations.md`](preregistrations.md).

All six sessions are done. Sessions 1 to 5 were built on a synthetic file in the same layout
(Google Drive refused every download then, "Quota exceeded"); the real 2026 file arrived
later and session 6 ran everything on it: 9,966 games, 1 January to 6 December 2026. The
model's scores, the notebook, the query example and [`ANALYSIS.md`](../ANALYSIS.md) are real
data. The rows below are from the synthetic file, except the 36-game extract of the real
2024 file:

| What | Number |
|---|---|
| A year-sized synthetic file: 10,000 games, 120,000 CSV rows, 45 MB | loaded in **9.5 s** end to end (median of 3): 0.3 s to read, 0.9 s to validate and split, 8.3 s to write |
| Synthetic: rows written | 20,000 `fact_game` + 100,000 `fact_player_game`, 73.8 MB of database |
| Synthetic: loading the same file again | **8.80 s**, and every table's row count is unchanged (the script asserts it) |
| `COPY` instead of one `INSERT` per row | write step 17.37 s → 8.59 s on the same file, measured at `c24cddb` and `37a5794` (the "before" run is [`load-s13.json` at `c24cddb`](https://github.com/Julminus/rift-analytics/blob/c24cddb/docs/results/load-s13.json)) |
| Synthetic: the same write from a container on the compose network | 4.3 s, one run (about half the host time is Docker Desktop's port forwarding; see [`docs/results/README.md`](results/README.md)) |
| A 36-game extract of the real 2024 file (432 rows; not in this repo) | all 36 games and 360 player rows loaded, none dropped; 4 player rows named "unknown player" load without a player key |
| Synthetic (2,000 games): load test, API in Docker (4 workers), 100 Locust users, 60 s | 96.6 req/s, p50 24 ms, p95 120 ms, 0 failures in 5,778 requests ([`locust-s17-100users-4workers_stats.csv`](results/locust-s17-100users-4workers_stats.csv)) |
| Synthetic: the same with 1 worker | 50.7 req/s (saturated), p50 890 ms, p95 2.3 s, 0 failures in 3,030 |
| Synthetic: 20 users, 1 worker | 19.8 req/s, p50 22 ms, p95 95 ms, 0 failures in 1,186 |
