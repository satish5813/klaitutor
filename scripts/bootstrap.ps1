# Windows PowerShell local bootstrap. Needs: uv, Node 20+, PostgreSQL (psql/createdb on PATH) or `docker compose up db`.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location "$Root/apps/api"
if (-not (Test-Path .env)) { Copy-Item "$Root/.env.example" .env }
uv sync
foreach ($db in "tutor_dev", "tutor_test") {
  $exists = psql -d postgres -tAc "select 1 from pg_database where datname='$db'"
  if ($exists -ne "1") { createdb $db }
}
uv run alembic upgrade head
uv run python -m app.seed
Set-Location "$Root/apps/web"; npm ci
Write-Host "Ready. Run scripts/dev.ps1 (API :8100, web :3000)"
