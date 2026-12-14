# Operations (pilot)

Everything here was measured or exercised on one local machine (Apple M4, 10 cores, PostgreSQL 17 via Homebrew,
single uvicorn process with `--reload`, Next.js dev server). Nothing was deployed. Do not treat any figure as a
production capacity claim.

## Measured limits (2026-12-14)
`scripts/load.py`, read traffic of a busy class (map, plan, lesson material, due recalls, one staff dashboard per ten
users), demo data (one course, two learners):

| Concurrent users | Throughput | p95 latency (slowest endpoint) | Errors |
|---|---|---|---|
| 10 | 334 req/s | 81 ms (faculty class view) | 0 |
| 50 | 298 req/s | 340 ms (faculty class view) | 0 |

The single dev process saturates near 300 req/s; beyond that latency grows with users. Not measured: production
server settings (multiple workers, no `--reload`), large cohorts, real AI provider latency, file uploads under load.
Re-measure on the target host before a pilot with real learners.

Other limits in code: diagnostic and practice items per concept are whatever the course bank holds (the demo has
2 to 8 per concept); ERP feeds up to 20,000 people and 100,000 enrolments per sync; uploads are capped at 25 MB per file
(`max_upload_mb`); model calls are capped by budgets and a per-process rate ceiling.

## Content rights
Sources carry a rights field (owned, licensed, open, permission_pending, unknown). Only owned, licensed or open, extracted and
reviewed pages are used as evidence for generated drafts or tutor answers. Generated material is a draft until a
person approves it; curated demo content is labelled demo. Learner uploads and course documents are treated as
untrusted data and never as instructions.

## Provisioning
1. PostgreSQL 16+ database per environment; run `uv run alembic upgrade head` (migrations 0001 to 0017).
2. Create the institution and first admin with the seed tooling or `POST /api/v1/admin/people`; do not use demo data.
3. Set `COOKIE_SECURE=true` behind HTTPS, keep the API and runner on a private network, and set a strong
   `RUNNER_TOKEN`. Leave `AI_MODE=off` until prices, budgets and keys are configured and verified.
4. Schedule `uv run python -m app.retention remind` (hourly) and `uv run python -m app.proctor purge` (daily).
5. Point the web app's API rewrite at the API host and check `/api/v1/health`.

## Backups and restore
- `scripts/backup.sh` writes a plain SQL dump (`PG_DUMP_URL`, `BACKUP_DIR`). Schedule it and copy dumps off the host.
- `scripts/restore.sh <dump> <new_db>` restores only into a new database and refuses an existing name. Check
  `/api/v1/health` against the restored database before switching over.
- `tests/test_27_ops.py` backs up, restores into a scratch database and compares row counts and the migration head.
- Uploaded files live under `STORAGE_DIR`; back that folder up with the same schedule.

## Retention
- Proctoring events: 30 days, then purged unless an open incident or appeal holds them; closed incidents: 365 days.
- Audit log, decisions and evidence: kept for the life of the course record (needed to replay rule decisions).
- Reminders are in-app only. Recall schedules follow the course's interval ladder (default 1, 3, 7, 14, 30, 60, 90 days).
- Demo data is labelled (`is_demo`) and can be identified for removal; there is no automatic deletion of learner data.

## Release and rollback
- Course content: a version is published through the release check (blocking issues must be fixed). Published
  versions are frozen and enrolments are pinned. Roll back with `POST /api/v1/versions/{id}/rollback` (reason
  required, audited); learners already pinned stay on their version unless `repin` is chosen.
- Application: migrations are reversible for the recent steps (`alembic downgrade 0015` then `upgrade head` is
  tested). To roll back a release, take a backup, deploy the previous build, then downgrade only if the newer
  migration's columns are not yet relied on. Always restore into a new database rather than over a live one.

## Unresolved integrations (not verified against real services)
- AI providers (Gemini primary, OpenAI reviewer): adapters exist; never called with real keys. Batch API unused.
- Provider invoices: statement matching works on entered figures; no invoice feed.
- ERP: read-only adapter and feed contract; only the demo feed and uploaded files were exercised.
- Proctoring: adapter contract and fixture only; no institutional proctoring API was available.
- Speech-to-text for vivas: fixture only; browser speech recognition depends on the device.
- Single sign-on: flag exists (`SSO_ENABLED`); no identity provider connected. ERP-created accounts have no password.
- OCR for scanned PDFs: not installed; low-text pages are flagged for manual correction. Text PDFs, HTML course
  pages, PPTX and DOCX are read; tables in PDFs are rebuilt from their column layout.
- Background worker with Redis: configured in Compose, not exercised by tests (jobs ran inline).
- Email or SMS reminders: none.
