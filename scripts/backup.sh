#!/usr/bin/env sh
# Non-destructive logical backup of the dev database to backups/ (git-ignored). Restore: scripts/restore.sh <file> <new_db>
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DIR="${BACKUP_DIR:-$ROOT/backups}"
mkdir -p "$DIR"
OUT="$DIR/tutor_dev-$(date -u +%Y%m%dT%H%M%SZ).sql"
pg_dump --no-owner "${PG_DUMP_URL:-postgresql://localhost/tutor_dev}" > "$OUT"
echo "Backup written to $OUT"
