#!/usr/bin/env sh
# Regenerate the typed web client from the API's OpenAPI schema (no server needed).
set -e
cd "$(dirname "$0")/../apps/api"
uv run python -c "import json; from app.main import app; print(json.dumps(app.openapi()))" > ../web/openapi.json
cd ../web && npx openapi-typescript openapi.json -o src/lib/api-types.ts
