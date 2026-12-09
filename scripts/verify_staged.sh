#!/usr/bin/env bash
# Test exactly what is staged, installed from scratch.
#
# Exports the git index (not the working tree) to a temporary directory, installs it
# from the lockfile and runs every gate CI runs. A file that was changed but not staged,
# or a dependency that is only in the local .venv, cannot make this pass. The Postgres
# tests must run, not skip: start it first with `make db`.
#
#     git add -p && bash scripts/verify_staged.sh && git commit
set -euo pipefail

root="$(git rev-parse --show-toplevel)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

git -C "$root" checkout-index --all --force --prefix="$tmp/"
cd "$tmp"
export UV_LINK_MODE=copy RIFT_REQUIRE_POSTGRES=1

uv sync --locked --quiet
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen mypy
uv run --frozen pytest -q --cov --cov-report=term-missing:skip-covered
uv run --frozen rift-analytics --help > /dev/null
echo "staged tree OK"
