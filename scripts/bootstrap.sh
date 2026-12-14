#!/usr/bin/env sh
# macOS/Linux local bootstrap. Needs: uv, Node 20+, PostgreSQL reachable at DATABASE_URL (or `docker compose up db`).
# Never drops data. Creates tutor_dev/tutor_test if missing, migrates, seeds demo data.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/apps/api"
[ -f .env ] || cp "$ROOT/.env.example" .env
uv sync
for db in tutor_dev tutor_test; do
  psql -d postgres -tAc "select 1 from pg_database where datname='$db'" | grep -q 1 || createdb "$db"
done
uv run alembic upgrade head
uv run python -m app.seed
cd "$ROOT/apps/web" && npm ci
echo "Ready. Run: scripts/dev.sh   (API :8100, web :3000)"
