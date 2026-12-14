#!/usr/bin/env sh
# Every check must pass; the script stops at the first failure (each command on its own line so `set -e` applies).
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/apps/api"
uv run ruff check app tests
uv run pytest
cd "$ROOT/apps/web"
npm run -s lint
npm run -s typecheck
npm run -s test
echo "All checks passed."
