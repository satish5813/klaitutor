# Adaptive course tutor (pilot)

A course-agnostic learning platform: faculty upload course material, review and publish it as a knowledge map; learners
take a short diagnostic, get a plan built by a deterministic rule engine, learn through approved material and
alternatives, practise, sit tests, and come back for spaced recall. Faculty see evidence, outcomes attainment and an
intervention inbox. AI is optional and off by default: every learner journey works without it.

This is a **pilot build verified on a local machine only**. It is not production-ready; see
[docs/operations.md](docs/operations.md) for measured limits and what has not been verified.

## Layout
- `apps/api`: FastAPI, SQLAlchemy 2, Alembic, PostgreSQL. API under `/api/v1` (OpenAPI docs at `/api/v1/docs`).
- `apps/web`: Next.js 16, React 19, Tailwind 4. Typed client generated from the API (`scripts/gen-api.sh`).
- `apps/runner`: isolated read-only SQL runner for coding exercises (local process, token-protected).
- `scripts/`: bootstrap, dev, tests, backup/restore, load check. `docs/`: adapters, operations, demo script.
- `tutor-spec/`: the build specification. `STATUS.md`: what was built per step, with recorded test results.
- Lockfiles: `apps/api/uv.lock`, `apps/web/package-lock.json`.

## Set up (macOS/Linux)
Needs uv, Node 20+, PostgreSQL 16+ on localhost (or `docker compose up db`), and Google Chrome for browser tests.
```bash
scripts/bootstrap.sh
```
```bash
scripts/dev.sh
```
Web http://localhost:3000 · API http://localhost:8100/api/v1 · health http://localhost:8100/api/v1/health.
Windows: `scripts/bootstrap.ps1` then `scripts/dev.ps1`.

Bootstrap never drops data: it creates `tutor_dev` and `tutor_test` if missing, migrates and seeds a labelled demo
course (Business Analytics Essentials: an SQL joins slice and a non-coding KPI slice). Demo accounts (admin,
coordinator, faculty, auditor, two learners at `@demo.example.org`) get generated passwords written to
`apps/api/var/dev-credentials.json` (git-ignored, owner-only). Nothing is published outside localhost.

## Configuration (`apps/api/.env`, see `.env.example`)
| Setting | Default | Meaning |
|---|---|---|
| `AI_MODE` | `off` | `off`, `fixture` (deterministic local drafts, no network, no cost) or `live` (needs keys, dated prices and a budget) |
| `CODE_RUNNER_URL`, `RUNNER_TOKEN` | unset | coding exercises run only through the isolated runner |
| `PROCTOR_PROVIDER` | unset | none, `fixture` or `http` adapter (docs/proctoring-adapter.md) |
| `ERP_PROVIDER` | unset | none, `fixture` or `http`, read-only (docs/erp-adapter.md) |
| `TRANSCRIPTION_PROVIDER` | unset | server speech-to-text for vivas; browser speech and typed answers work without it |
| `CELERY_EAGER` | `true` | jobs run inline; set `false` with Redis and a worker for background jobs |

## Tests
```bash
scripts/test.sh
```
That runs ruff and pytest (API, against `tutor_test`) and eslint, tsc and vitest (web). Browser flows (desktop and
mobile, with accessibility checks) need the dev servers running:
```bash
cd apps/web && npm run e2e
```
Load check against the running API:
```bash
cd apps/api && uv run python ../../scripts/load.py --users 20 --seconds 30
```

## Demo
Follow [docs/demo-script.md](docs/demo-script.md).
