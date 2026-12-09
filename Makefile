# Recipes stay single-line calls so they run the same under sh (Linux/CI) and cmd.exe
# (GNU make on Windows without Git Bash on PATH).
# The CLI reads RIFT_DATABASE_URL, else the compose.yaml Postgres (127.0.0.1:5433/rift).
YEAR ?= 2026
DATA ?= data/raw/$(YEAR)_LoL_esports_match_data_from_OraclesElixir.csv

.PHONY: help setup db lint format typecheck test fetch fixture migrate load run docker measure clean

help:
	@echo "setup      install deps (+ pre-commit hooks)"
	@echo "db         start Postgres (compose.yaml, 127.0.0.1:5433)"
	@echo "lint       ruff check + format check"
	@echo "format     apply ruff fixes and formatting"
	@echo "typecheck  mypy (strict) on src/"
	@echo "test       pytest with coverage (needs make db; the Postgres tests skip without it)"
	@echo "fetch      download YEAR=$(YEAR) from Oracle's Elixir into data/raw"
	@echo "fixture    write a synthetic 2,000-game CSV to data/raw/fixture.csv"
	@echo "migrate    create or upgrade the star schema"
	@echo "load       load DATA=$(DATA)"
	@echo "run        db + migrate + load"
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

docker:
	docker build -t rift-analytics:dev .

measure:
	uv run python scripts/measure_load.py --out docs/results/load-s13.json

clean:
	uv run python -c "import shutil; [shutil.rmtree(p, ignore_errors=True) for p in (\".pytest_cache\", \".mypy_cache\", \".ruff_cache\", \"htmlcov\", \"dist\")]"
