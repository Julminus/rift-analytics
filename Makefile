# Recipes stay single-line calls so they run the same under sh (Linux/CI) and cmd.exe
# (GNU make on Windows without Git Bash on PATH).
# The CLI reads RIFT_DATABASE_URL, else the compose.yaml Postgres (127.0.0.1:5433/rift).
export MSYS_NO_PATHCONV := 1
YEAR ?= 2026
DATA ?= data/raw/$(YEAR)_LoL_esports_match_data_from_OraclesElixir.csv

.PHONY: help setup db lint format typecheck test fetch fixture migrate load run query notebook train drift serve stack loadtest docker measure clean

help:
	@echo "setup      install deps (+ pre-commit hooks)"
	@echo "db         start Postgres (compose.yaml, 127.0.0.1:5433)"
	@echo "lint       ruff check + format check"
	@echo "format     apply ruff fixes and formatting"
	@echo "typecheck  mypy (strict) on src/"
	@echo "test       pytest with coverage (needs make db; without it the Postgres tests skip and coverage fails)"
	@echo "fetch      download YEAR=$(YEAR) from Oracle's Elixir into data/raw"
	@echo "fixture    write a synthetic 2,000-game CSV to data/raw/fixture.csv"
	@echo "migrate    create or upgrade the star schema"
	@echo "load       load DATA=$(DATA)"
	@echo "run        db + migrate + load"
	@echo "query      run Q=side_win_rates (or another file in src/rift_analytics/sql/)"
	@echo "notebook   re-run notebooks/eda.ipynb on what is loaded"
	@echo "train      fit the 15-minute win-probability models; MLflow in mlruns.db, model in models/"
	@echo "           also rewrites docs/results/model-s15.json (the synthetic results; on real data use the CLI)"
	@echo "drift      check models/win15.joblib on the games outside its training patches (exit 3: alert, 4: too few games)"
	@echo "serve      the GraphQL API at http://127.0.0.1:8000/graphql (explorer in a browser)"
	@echo "stack      everything in Docker: Postgres, MLflow (:5000), the API (:8000), on a synthetic"
	@echo "           file, or on FILE=<a CSV in data/raw/> (use a fresh database for real data)"
	@echo "loadtest   60 s of Locust (USERS=100) against the stack's API; CSVs in loadtest/out/"
	@echo "docker     build the CLI image"
	@echo "measure    time the load on synthetic data into docs/results/load-s13.json"

setup:
	uv sync
	uv run pre-commit install

db:
	docker compose up -d --wait postgres

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff check --fix .
	uv run ruff format .

typecheck:
	uv run mypy

test:
	uv run pytest --cov --cov-report=term-missing

fetch:
	uv run rift-analytics fetch $(YEAR)

fixture:
	uv run rift-analytics fixture --games 2000 --out data/raw/fixture.csv

migrate:
	uv run rift-analytics migrate

load:
	uv run rift-analytics load $(DATA)

run: db migrate load

Q ?= side_win_rates
query:
	uv run rift-analytics query $(Q)

notebook:
	uv run --group notebook jupyter nbconvert --to notebook --execute --inplace notebooks/eda.ipynb

train:
	uv run rift-analytics train --json docs/results/model-s15.json

drift:
	uv run rift-analytics drift

serve:
	uv run rift-analytics serve

# FILE: a CSV in data/raw/ to load; without it, a synthetic file made inside the container.
FILE ?=
STACK_LOAD = $(if $(FILE),rift-analytics load /data/raw/$(FILE),rift-analytics fixture --games 2000 --seed 14 --out /tmp/f.csv && rift-analytics load /tmp/f.csv)
stack:
	docker compose up -d --wait postgres mlflow
	docker compose run --rm cli migrate
	docker compose run --rm --entrypoint sh cli -c "$(STACK_LOAD)"
	docker compose run --rm cli train --tracking-uri http://mlflow:5000 --out /models
	docker compose up -d --wait --force-recreate api

export USERS ?= 100
loadtest:
	docker compose run --rm locust

docker:
	docker build -t rift-analytics:dev .

measure:
	uv run python scripts/measure_load.py --out docs/results/load-s13.json

clean:
	uv run python -c "import shutil; [shutil.rmtree(p, ignore_errors=True) for p in (\".pytest_cache\", \".mypy_cache\", \".ruff_cache\", \"htmlcov\", \"dist\")]"
