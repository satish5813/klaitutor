#!/usr/bin/env sh
# Starts the code runner (:8200), API (:8100) and web (:3000). Jobs run inline unless CELERY_EAGER=false and a worker is running.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
[ -f "$ROOT/apps/api/.env" ] && set -a && . "$ROOT/apps/api/.env" && set +a
(cd "$ROOT/apps/runner" && RUNNER_TOKEN="${RUNNER_TOKEN:-}" python3 runner.py --port 8200) &
(cd "$ROOT/apps/api" && uv run uvicorn app.main:app --reload --port 8100) &
cd "$ROOT/apps/web" && npm run dev
