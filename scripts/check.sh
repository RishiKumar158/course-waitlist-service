#!/usr/bin/env bash
# Run every quality gate: lint, formatting, strict typing, tests.
# Usage: ./scripts/check.sh            (add --mutation to also run the mutation check)
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== ruff (lint)";        uv run ruff check .
echo "== ruff (format)";      uv run ruff format --check .
echo "== mypy (strict)";      uv run mypy
echo "== pytest";             uv run pytest -q
if [[ "${1:-}" == "--mutation" ]]; then
  echo "== mutation check";   uv run python scripts/mutation_check.py
fi
echo "All checks passed."
