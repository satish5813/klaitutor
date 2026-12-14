#!/usr/bin/env sh
# Restore a logical backup into a NEW database. Refuses to touch a database that already exists.
# Usage: scripts/restore.sh backups/tutor_dev-<stamp>.sql tutor_restore_check
set -e
FILE="$1"; DB="$2"
[ -f "$FILE" ] && [ -n "$DB" ] || { echo "usage: restore.sh <backup.sql> <new_database_name>"; exit 2; }
if psql -d postgres -tAc "select 1 from pg_database where datname='$DB'" | grep -q 1; then
  echo "Database $DB already exists; restore only into a new database."; exit 3
fi
createdb "$DB"
psql -q -v ON_ERROR_STOP=1 -d "$DB" -f "$FILE" >/dev/null
echo "Restored $FILE into $DB. Point DATABASE_URL at it, check /api/v1/health, then switch over."
