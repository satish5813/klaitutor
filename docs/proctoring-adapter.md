# Proctoring adapter (contract `proctor-v1`)

## What was inspected
No institutional proctoring implementation, API description or client library was available in this repository or the
build specification when step 23 was built. Nothing here assumes one exists. Until a real service is connected and passes
the health check below, every proctored test runs with `protected: false` and the admin page says the service is
unavailable.

## Settings (server)
| Variable | Meaning |
|---|---|
| `PROCTOR_PROVIDER` | empty (off, default), `fixture` (local test adapter, nothing leaves the device), or `http` |
| `PROCTOR_API_URL` | base URL of the institution's service or of a thin shim in front of it (`http` only) |
| `PROCTOR_TOKEN` | bearer token sent to that service |
| `PROCTOR_EVENT_RETENTION_DAYS` | default 30; events are deleted after this unless an open case holds them |
| `PROCTOR_INCIDENT_RETENTION_DAYS` | default 365; closed incidents are deleted after this |

Retention runs with `uv run python -m app.proctor purge` (schedule it daily).

## What the existing service must expose (or a shim must translate)
- `GET /health` → `{"ok": true, "contract": "proctor-v1"}`. Anything else means unavailable.
- `POST /sessions` with `{"external_ref": "<attempt id>", "camera": bool, "microphone": bool, "screen": bool}` →
  `{"ref": "<provider session id>", "client": {...}}`. `client` is passed unchanged to the exam page (for example a
  join URL or token the provider's own browser component needs). It must not start a continuous cloud feed unless the
  institution has approved that for the test.
- `POST /sessions/{ref}/stop` → 2xx. Called on submit, on time-out auto-submit, and recorded as
  `provider_stop_failed` if it fails.

Map these three calls onto the real API once its documentation is available, and record the mapping here.

## What this product records itself
Named events only: notice accepted, devices granted or denied, alternative used, access requested, provider
started/unavailable/stopped, camera started/stopped, track ended, tab hidden/visible, full-screen exit and entry, entire screen
shared, screen sharing stopped, a window or tab shared instead of the entire screen, disconnect. No
images, audio or video are stored by this product. Events are reviewed by people. They never change marks, and they
never lead to an automatic penalty; an incident is opened, decided and appealed by people (appeals are decided by a
coordinator or admin other than the first reviewer).

## Topic exams (ladder-v1)
An admin sets proctoring per course for its topic exams (Proctoring page, "Topic exams"; stored in
`course.settings.topic_exam_proctoring`): mode, camera, microphone, entire-screen share, full screen, and the alternative for a
learner who cannot use them. The prerequisite check is never proctored. The browser asks for the entire screen
(`getDisplayMedia`, checked by `displaySurface == "monitor"`); while full screen or the screen share is missing the questions
are hidden and a button brings them back. Until a service passes the health check, camera and screen stay on the device and
the learner is told so. Events are recorded with no blueprint and appear in Session reviews as "Topic exam: <topic>".
